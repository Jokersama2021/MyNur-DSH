# SPDX-License-Identifier: Apache-2.0
"""Exercise the local picker using only synthetic data and temporary games."""

from contextlib import redirect_stderr, redirect_stdout
import http.client
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import connect
import play_live
import projects
from signals import timeline


def demo_source(label="CH5"):
    return dict(name="MyNur EEG", source_id="local-mock", rate_hz=500, channels=["CH1", label])


class ConnectTest(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        projects.run_tool(self.root, "create_project", {
            "project_id": "speed", "template_id": "racer",
            "config": {"title": "河湾赛车", "goal": 5, "threshold": 0.6},
        })
        self.file = self.root / "同学的游戏 (2).html"
        self.file.write_bytes((self.root / "speed" / "index.html").read_bytes())

    def run_cli(self, *args, answers=()):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err), patch("builtins.input", side_effect=answers):
            status = connect.main(args)
        log = out.getvalue() + err.getvalue()
        self.assertNotIn(str(self.root), log)
        return status, log

    def test_offline_inspection_and_no_hardware_check(self):
        with patch.object(connect, "list_sources") as probe, patch.object(connect, "GameServer") as host:
            for game in (self.file, self.root / "speed"):
                code, result = self.run_cli("--inspect", str(game))
                self.assertEqual(code, 0)
                for phrase in ("河湾赛车", "60%", "稳定  第 9 秒达标", "断流  第 17 秒达标"):
                    self.assertIn(phrase, result)
            self.assertEqual(self.run_cli("--check")[0], 0)
            self.file.write_text("<html>Not a game</html>", encoding="utf-8")
            self.assertEqual(self.run_cli("--inspect", str(self.file)), (1, connect.BAD_GAME + "\n"))
            probe.assert_not_called()
            host.assert_not_called()

    def test_legacy_blank_titles_are_repairable_and_new_games_require_visible_text(self):
        name, template, config = projects.load_game(self.file)
        for blank in ("\u2800", "\u3164", "\ufe0f", " \u0301 ", "\u115f\u1160", "\uffa0"):
            with self.subTest(title=ascii(blank)):
                with self.assertRaises(projects.ToolError):
                    projects._config(template, dict(config, title=blank))
                original = projects._render(name, template, dict(config, title=blank))
                self.file.write_bytes(original)
                game = connect.inspect_game(self.file)
                self.assertIn("未命名", game.title)
                self.assertIn("编辑标题", game.summary)
                self.assertEqual(original, game.page)
                self.assertEqual(self.file.read_bytes(), original)
        for title in ("星光", "🏁", "e\u0301", "平原\u2800"):
            self.assertEqual(projects._config(template, {"title": title})["title"], title)

    def test_every_decision_requires_explicit_input(self):
        with patch.object(connect, "list_sources", return_value=[demo_source()]) as probe, \
                patch.object(connect, "GameServer") as host, patch.object(connect.webbrowser, "open") as browser:
            for progress in ([], ["1"], ["1", "1"], ["1", "1", "2"]):
                for cancel in ("", "q", EOFError(), KeyboardInterrupt()):
                    status, _ = self.run_cli("--text", str(self.file), answers=[*progress, cancel])
                    self.assertEqual(status, 0)
                    self.assertEqual(probe.call_count, int(bool(progress)))
                    probe.reset_mock()
            host.assert_not_called()
            browser.assert_not_called()

    def test_empty_missing_or_unreadable_sources_do_not_start_a_game(self):
        with patch.object(connect, "GameServer") as host, patch.object(connect, "list_sources") as probe:
            for value in ([], [demo_source("CH5\n")], [dict(demo_source(), source_id=" ")]):
                probe.return_value = value
                status, log = self.run_cli("--text", str(self.file), answers=["1"])
                self.assertEqual(status, 1)
                self.assertIn(connect.NO_SOURCES, log)
            probe.side_effect = RuntimeError("Private detail")
            status, log = self.run_cli("--text", str(self.file), answers=["1"])
            self.assertEqual(status, 1)
            self.assertIn(connect.NO_LSL, log)
            self.assertNotIn("Private detail", log)
            host.assert_not_called()

    def test_choose_by_index_and_close_even_when_browser_cannot_open(self):
        second = dict(demo_source(), source_id="second-id")
        with patch.object(connect, "list_sources", return_value=[demo_source(), second]), \
                patch.object(connect, "GameServer") as host, \
                patch.object(connect.webbrowser, "open", side_effect=OSError) as browser:
            instance = host.return_value
            instance.url = "http://127.0.0.1:0/demo/"
            status, result = self.run_cli("--text", answers=[
                f'"{self.file}"', "1", "0", "3", "2", "CH1", "2", "1", EOFError(),
            ])
            self.assertEqual(status, 0)
            self.assertIn(instance.url, result)
            self.assertEqual(host.call_args.args, (self.file, "second-id", "CH5"))
            self.assertEqual(host.call_args.kwargs["expected_page"], self.file.read_bytes())
            browser.assert_called_once_with(instance.url)
            instance.shutdown.assert_called_once()
            instance.__exit__.assert_called_once()

    def test_new_valid_game_substituted_after_confirmation_needs_fresh_selection(self):
        chosen = connect.inspect_game(self.file)
        projects.run_tool(self.root, "create_project", {"project_id": "other"})
        self.file.write_bytes((self.root / "other" / "index.html").read_bytes())
        with patch.object(play_live.GameServer, "server_bind") as bind, self.assertRaises(connect.Notice):
            with chosen.open(demo_source(), "CH1"):
                self.fail("A changed game must not start")
        bind.assert_not_called()

    def test_loopback_only_starts_game_input_on_an_explicit_frame_request(self):
        seen = []

        def stream(source, channel, *, stop):
            seen.append((source, channel))
            yield from timeline("dropout")

        def build(*args, **kwargs):
            return play_live.GameServer(*args, producer=stream, **kwargs)

        game = connect.inspect_game(self.file)
        with patch.object(connect, "GameServer", side_effect=build), game.open(demo_source(), "CH5") as url:
            loc = urlsplit(url)
            self.assertEqual(loc.hostname, "127.0.0.1")
            for suffix in ("", "frames"):
                conn = http.client.HTTPConnection(loc.hostname, loc.port, timeout=3)
                try:
                    self.assertEqual(seen, [])
                    conn.request("GET", loc.path + suffix, headers={"Accept": "text/event-stream"})
                    response = conn.getresponse()
                    self.assertEqual(response.status, 200)
                    data = response.read()
                    self.assertNotIn(b"local-mock", data)
                    if not suffix:
                        self.assertIn(b"new EventSource", data)
                finally:
                    conn.close()
            frames = [json.loads(s[6:]) for s in data.splitlines() if s.startswith(b"data: ")]
            self.assertEqual(frames, timeline("dropout"))
            self.assertEqual(seen, [("local-mock", "CH5")])
        self.assertEqual(self.file.read_bytes(), game.page)

    def test_missing_or_unreadable_files_show_a_path_free_message(self):
        for name in ("connect", "connect_ui", "play_live", "projects", "signals", "mynur_signal"):
            shutil.copy(ROOT / (name + ".py"), self.root)
        for name in ("requirements-live.txt", "live.js"):
            shutil.copy(ROOT / name, self.root)
        shutil.copytree(ROOT / "templates", self.root / "templates")
        def check():
            return subprocess.run([sys.executable, "-IBS", "connect.py", "--check"], cwd=self.root,
                                  capture_output=True, encoding="utf-8", timeout=10)
        self.assertEqual(check().returncode, 0)
        for broken in ("mynur_signal", "signals", "projects", "play_live", "connect_ui"):
            path = self.root / (broken + ".py")
            for truncated in (False, True):
                if truncated:
                    path.write_bytes(b"def incomplete(")
                else:
                    path.unlink()
                run = check()
                self.assertEqual(run.returncode, 1)
                self.assertEqual(run.stderr.strip(), connect.INCOMPLETE)
                shutil.copy(ROOT / path.name, path)
