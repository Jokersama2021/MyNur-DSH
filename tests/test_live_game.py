# SPDX-License-Identifier: Apache-2.0
"""End-to-end loopback tests. The fake producer never opens an LSL stream."""
import http.client
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN))
import projects
from play_live import GameServer, _wire_frame, _Subscription
from signals import timeline


class ProjectTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve() / "中文 课堂"
        self.folder = self.root / "sail"
        self.page = self.folder / "index.html"

    def create(self, template="lighthouse"):
        return projects.run_tool(self.root, "create_project", {
            "project_id": "sail", "template_id": template, "config": {"threshold": 0.4},
        })

    def test_cli_portability_and_no_overwrite(self):
        command = [sys.executable, "-I", "-B", "-X", "utf8", str(PLUGIN / "create.py"),
                   "sail", "--template", "racer", "--output-root", str(self.root),
                   "--threshold", "0.4", "--title", "追光", "--goal", "3"]
        result = subprocess.run(command, capture_output=True, timeout=8, check=True, cwd=self.root.parent)
        self.assertEqual(Path(result.stdout.decode("utf-8").strip()), self.page)
        original = self.page.read_bytes()
        self.assertEqual(projects.validated_page(self.folder), original)
        self.assertIn("追光".encode("utf-8"), original)
        self.assertNotIn(b"new EventSource", original)
        duplicate = subprocess.run(command, capture_output=True, timeout=8)
        self.assertNotEqual(duplicate.returncode, 0)
        self.assertEqual(original, self.page.read_bytes())

    def test_installed_templates_allow_pnpm_links_and_normalize_line_endings(self):
        cache = self.root.parent / "store.html"
        templates = self.root.parent / "templates"
        templates.mkdir()
        data = (PLUGIN / "templates/lighthouse.html").read_bytes().replace(b"\r\n", b"\n")
        cache.write_bytes(data.replace(b"\n", b"\r\n"))
        os.link(cache, templates / "lighthouse.html")
        with patch.object(projects, "_TEMPLATES", templates):
            self.create()
            normalized = self.page.read_bytes()
            self.assertNotIn(b"\r\n", normalized)
            self.page.write_bytes(normalized.replace(b"\n", b"\r\n"))
            self.assertEqual(projects.validated_page(self.folder), normalized)
            os.link(self.page, self.root / "other.html")
            with self.assertRaises(projects.ToolError) as exc:
                projects.validated_page(self.folder)
            self.assertEqual(exc.exception.code, "unsafe_file")

    def test_partial_install_verifies_remaining_game_and_reports_missing_template(self):
        import connect

        self.create()
        projects.run_tool(self.root, "create_project", {"project_id": "speed", "template_id": "racer"})
        games = {"lighthouse": self.page, "racer": self.root / "speed/index.html"}
        for present, missing in (("lighthouse", "racer"), ("racer", "lighthouse")):
            templates = self.root / present
            templates.mkdir()
            name = present + ".html"
            (templates / name).write_bytes((PLUGIN / "templates" / name).read_bytes())
            with self.subTest(present=present), patch.object(projects, "_TEMPLATES", templates):
                self.assertEqual(projects.validated_page(games[present]), games[present].read_bytes())
                with self.assertRaises(projects.ToolError) as exc:
                    projects.load_game(games[missing].parent)
                self.assertEqual(exc.exception.code, "template_unavailable")
                with self.assertRaises(connect.Notice) as notice:
                    connect.inspect_game(games[missing])
                self.assertEqual(str(notice.exception), connect.INCOMPLETE)
                changed = templates / "changed.html"
                changed.write_bytes(games[present].read_bytes() + b"<!-- changed -->")
                with self.assertRaises(projects.ToolError):
                    projects.validated_page(changed)

    def test_missing_templates_and_modified_game_are_distinct(self):
        self.create()
        with patch.object(projects, "_TEMPLATES", self.root / "missing"):
            with self.assertRaises(projects.ToolError) as exc:
                projects.validated_page(self.folder)
        self.assertEqual(exc.exception.code, "template_unavailable")
        with self.page.open("ab") as page:
            page.write(b"<!-- changed -->")
        with self.assertRaises(projects.ToolError) as exc:
            GameServer(self.folder, "demo", "CH1")
        self.assertEqual(exc.exception.code, "invalid_project")

    def test_installation_lost_after_selection_does_not_blame_the_game(self):
        import connect
        import play_live

        self.create()
        game = connect.inspect_game(self.page)
        source = {"source_id": "private-id", "channels": ["CH1"]}

        def check_failure(message):
            with self.assertRaises(connect.InvalidGame) as verify:
                game.verify()
            self.assertEqual(str(verify.exception), message)
            with self.assertRaises(connect.InvalidGame) as launch:
                with game.open(source, "CH1"):
                    self.fail("A failed check must not start the game")
            self.assertEqual(str(launch.exception), message)

        with patch.object(play_live.ThreadingHTTPServer, "__init__", side_effect=AssertionError) as bind:
            with patch.object(projects, "_TEMPLATES", self.root / "missing"):
                check_failure(connect.INCOMPLETE)
            with patch.object(play_live, "__file__", str(self.root / "play_live.py")):
                check_failure(connect.INCOMPLETE)
                with patch.object(connect, "discover") as discover, patch.object(connect, "_prompt", return_value="1"), \
                        patch("builtins.print"), self.assertRaises(connect.InvalidGame) as failure:
                    connect.text_mode(self.page)
                self.assertEqual(str(failure.exception), connect.INCOMPLETE)
                discover.assert_not_called()
                bridge = (PLUGIN / "live.js").read_bytes().replace(b"\r\n", b"\n")
                path = self.root / "live.js"
                for name in ("connect_ui.py", "requirements-live.txt"):
                    (self.root / name).write_bytes((PLUGIN / name).read_bytes())
                for broken in (b"", bridge.split(b"function close()")[0],
                               bridge.replace(b"window.MyNurLive", b"window.MyNurLost")):
                    with self.subTest(length=len(broken)), patch.object(connect, "ROOT", self.root):
                        path.write_bytes(broken)
                        check_failure(connect.INCOMPLETE)
                        with patch("builtins.print"):
                            self.assertEqual(connect.main(["--check"]), 1)
                path.write_bytes(bridge.replace(b"\n", b"\r\n"))
                game.verify()
            with patch.object(Path, "read_bytes", side_effect=PermissionError("private-path")):
                check_failure(connect.INCOMPLETE)
            self.page.write_bytes(game.page + b"<!-- modified -->")
            check_failure(connect.CHANGED_GAME)
            bind.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows path normalization")
    def test_windows_aliases_are_rejected(self):
        for suffix in (" ", "."):
            with self.assertRaises(projects.ToolError) as exc:
                projects.run_tool(self.root.with_name("class" + suffix), "create_project",
                                  {"project_id": "test"})
            self.assertEqual(exc.exception.code, "unsafe_path")

    def start_game(self, producer):
        self.create()
        server = GameServer(self.folder, "test-stream", "Cz", producer=producer)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.03})
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)
        return server

    def connect(self, server, route="", **headers):
        c = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
        self.addCleanup(c.close)
        c.request("GET", server.path + route, headers=headers)
        response = c.getresponse()
        self.addCleanup(response.close)
        return response

    def test_only_subscribe_on_play_and_expose_only_control_frames(self):
        calls = []
        def simulation(source, channel, *, stop):
            calls.append((source, channel))
            for item in timeline("mixed"):
                yield dict(item, samples=[999], channel=channel, source_id=source)
        server = self.start_game(simulation)
        response = self.connect(server)
        self.assertEqual(response.status, 200)
        self.assertEqual(response.getheader("Cache-Control"), "no-store")
        page = response.read()
        self.assertIn(b"new EventSource", page)
        self.assertNotIn(b"test-stream", page)
        self.assertNotIn(b"new EventSource", self.page.read_bytes())
        self.assertEqual(self.connect(server, "frames").status, 404)
        self.assertEqual(self.connect(server, "index.html").status, 404)
        self.assertEqual(self.connect(server, Origin="https://example.com").status, 403)
        self.assertEqual(calls, [])
        response = self.connect(server, "frames", Accept="text/event-stream")
        self.assertEqual(response.status, 200)
        frames = [json.loads(line[6:]) for line in response.read().splitlines()
                  if line.startswith(b"data: ")]
        self.assertEqual(frames, timeline("mixed"))
        self.assertEqual(calls, [("test-stream", "Cz")])

    def test_new_game_stops_previous_stream_and_pause_releases_inlet(self):
        stopped = [threading.Event(), threading.Event()]
        running = []
        def simulation(source, channel, *, stop):
            index = len(running)
            running.append(stop)
            yield timeline("steady")[0]
            if stop.wait(4):
                stopped[index].set()
        server = self.start_game(simulation)
        for index in range(2):
            response = self.connect(server, "frames", Accept="text/event-stream")
            self.assertTrue(response.readline().startswith(b":"))
            self.assertEqual(response.readline().strip(), b"")
            self.assertTrue(response.readline().startswith(b"data:"))
        self.assertTrue(stopped[0].wait(1))
        response.close()
        self.assertTrue(stopped[1].wait(1))

    def test_peer_can_pause_during_discovery(self):
        first, second = socket.socketpair()
        with first, second:
            stop = _Subscription(first)
            self.assertFalse(stop.is_set())
            second.close()
            self.assertTrue(stop.is_set())

    def test_wire_rejects_invalid_or_stale_levels(self):
        ready = dict(tick=5, state="ready", valid=5, score=0.95)
        for bad in (dict(tick=4), dict(valid=3), dict(score=1.1), dict(score=True),
                    dict(score=float("nan")), dict(state="poor_quality", valid=0)):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                _wire_frame(dict(ready, **bad), 5)


class LauncherTests(unittest.TestCase):
    def test_browser_failure_keeps_the_local_url_available_until_ctrl_c(self):
        from io import StringIO
        import play_live

        args = ["play_live.py", "demo", "--source-id", "private-id", "--channel", "private-label"]
        for result in (False, OSError("private-error"), play_live.webbrowser.Error("private-error"),
                       True, None):
            argv = args + (["--no-browser"] if result is None else [])
            out, err = StringIO(), StringIO()
            with self.subTest(result=result), patch.multiple(sys, argv=argv, stdout=out, stderr=err), \
                    patch.object(play_live, "GameServer") as server, \
                    patch.object(play_live.webbrowser, "open", side_effect=[result]) as browser:
                game = server.return_value.__enter__.return_value
                game.url = "http://127.0.0.1:12345/demo/"
                game.serve_forever.side_effect = KeyboardInterrupt
                play_live.main()
                game.serve_forever.assert_called_once()
                server.return_value.__exit__.assert_called_once()
                if result is None:
                    browser.assert_not_called()
                else:
                    browser.assert_called_once_with(game.url)
                self.assertEqual("manually" in err.getvalue(), result is not None and result is not True)
                self.assertIn(game.url, out.getvalue())
                self.assertNotIn(game.url, err.getvalue())
                self.assertNotIn("private-", out.getvalue() + err.getvalue())


if __name__ == "__main__":
    unittest.main()
