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
from unittest.mock import Mock, patch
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
        with redirect_stdout(out), redirect_stderr(err), patch.object(sys, "stdin", StringIO()), \
                patch("builtins.input", side_effect=answers):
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

    def test_inspect_reports_the_selected_file_even_when_a_project_shares_its_id(self):
        # The adjacent speed project is a racer. Both files share its title and ID.
        for template, palette, expected in (
            ("racer", "aurora", "模板 逐光飞车（racer） · 配色 极光（aurora）"),
            ("lighthouse", "sunset", "模板 星港灯塔（lighthouse） · 配色 晚霞（sunset）"),
        ):
            with self.subTest(template=template):
                config = projects._config(template, {"title": "河湾赛车", "palette": palette,
                                                     "threshold": 0.83, "goal": 6})
                page = projects._render("speed", template, config)
                self.file.write_bytes(page)
                proc = subprocess.run([sys.executable, "-IBS", ROOT / "connect.py", "--inspect", self.file, "--show-settings"],
                                      cwd=self.root, input=b"", capture_output=True, timeout=10)
                self.assertEqual((proc.returncode, proc.stderr), (0, b""))
                lines = proc.stdout.decode("utf-8").splitlines()
                self.assertEqual(lines[0], "河湾赛车")
                self.assertIn("speed · 门槛 83% · 目标 6 星", lines[1])
                self.assertEqual(lines[-1], expected + " · 短名取自文件")
                code, plain = self.run_cli("--inspect", str(self.file))
                self.assertEqual((code, len(plain.splitlines())), (0, 7))
                self.assertEqual(plain.splitlines(), lines[:-1])
                self.assertEqual(self.file.read_bytes(), page)

    def test_preview_keeps_saved_forecast_and_matches_project_simulation(self):
        with patch.object(connect, "list_sources") as probe, patch.object(connect, "GameServer") as host:
            for template in projects.TITLES:
                project_id = "demo_" + template
                projects.run_tool(self.root, "create_project", {
                    "project_id": project_id, "template_id": template,
                    "config": {"threshold": 0.8400001, "goal": 6},
                })
                self.file.write_bytes((self.root / project_id / "index.html").read_bytes())
                before = self.file.read_bytes(), self.file.stat().st_mtime_ns
                saved = connect.inspect_game(self.file)
                self.assertIn("84.00001%", saved.summary)
                self.assertEqual(dict(saved.forecast)["综合"], "仅得 4 星")
                for preview in ({"threshold": 0}, {"goal": 20}, {"threshold": 0.84, "goal": 5}):
                    with self.subTest(template=template, preview=preview):
                        checked = connect.inspect_game(self.file, preview=preview)
                        for key in ("page", "summary", "forecast", "palette"):
                            self.assertEqual(getattr(checked, key), getattr(saved, key))
                        trial = projects.run_tool(self.root, "simulate_project", {
                            "project_id": project_id, "scenario": "all", "preview": preview,
                        })["preview"]
                        self.assertIn(f"目标 {trial['goal']} 星", checked.preview_summary)
                        self.assertEqual([name for name, _ in checked.preview_forecast], list(connect.SCENES.values()))
                        for key, name in connect.SCENES.items():
                            outcome = trial["results"][key]
                            text = (f"第 {outcome['completed_at']} 秒达标" if outcome["completed"]
                                    else f"仅得 {outcome['stars']} 星")
                            self.assertEqual(dict(checked.preview_forecast)[name], text)
                args = ("--inspect", str(self.file))
                code, original = self.run_cli(*args)
                self.assertEqual(code, 0)
                self.assertNotIn("临时试算", original)
                self.assertEqual(len(original.splitlines()), 7)
                code, settings = self.run_cli(*args, "--show-settings", "--preview-threshold", "0.84")
                self.assertEqual(code, 0)
                self.assertTrue(settings.startswith(original))
                self.assertIn("原作门槛（threshold） 0.8400001", settings.splitlines())
                code, both = self.run_cli(*args, "--preview-threshold", "0.84", "--preview-goal", "5")
                self.assertEqual(code, 0)
                self.assertTrue(both.startswith(original))
                self.assertIn("临时试算 · 门槛 84% · 目标 5 星 · 原文件不变", both)
                self.assertIn("试算·综合  第 26 秒达标（原作仅得 4 星）", both)
                trial = connect.inspect_game(self.file, preview={"threshold": 0.84, "goal": 5})
                outcomes = dict(trial.preview_forecast)
                for label, saved_result in saved.forecast:
                    self.assertIn(f"试算·{label}  {outcomes[label]}（原作{saved_result}）", both)
                self.assertEqual((self.file.read_bytes(), self.file.stat().st_mtime_ns), before)
            probe.assert_not_called()
            host.assert_not_called()

    def test_show_settings_requires_offline_inspection(self):
        with patch.object(connect, "inspect_game") as read, patch.object(connect, "list_sources") as probe:
            for extra in ([], ["--check"], ["--text"], ["--gui"]):
                with self.subTest(extra=extra), redirect_stderr(StringIO()) as err:
                    with self.assertRaises(SystemExit) as caught:
                        connect.main([*extra, "--show-settings"])
                    self.assertEqual(caught.exception.code, 2)
                    self.assertIn('--inspect "我的游戏.html" --show-settings', err.getvalue())
            read.assert_not_called()
            probe.assert_not_called()

    def test_invalid_preview_never_opens_a_file_or_starts_a_session(self):
        for change in ([], {"goal": True}, {"threshold": float("nan")}, {"title": "other"}):
            with self.subTest(change=change), self.assertRaises(projects.ToolError) as caught:
                connect.inspect_game(self.file, preview=change)
            self.assertEqual(caught.exception.code, "invalid_preview")
        level, goal = "--preview-threshold", "--preview-goal"
        args = ("--inspect", "private-game.html")
        cases = [
            ("--text", goal, "5"), ("--gui", level, "0.8"), ("--check", goal, "1"),
            (*args, goal, "1", goal, "2"), (*args, level, "0.5", level, "0.1"),
            (*args, goal, "0"), (*args, goal, "21"), (*args, goal, "1.5"),
            (*args, level, "nan"), (*args, level, "inf"), (*args, level, "-0.1"),
            (*args, level, "1.01"), (*args, level, "private-value"),
            (*args, level, "84"), (*args, level, "84%"),
        ]
        with patch.object(connect, "inspect_game") as read, patch.object(connect, "list_sources") as probe:
            for options in cases:
                with self.subTest(options=options), redirect_stderr(StringIO()) as err:
                    with self.assertRaises(SystemExit) as caught:
                        connect.main(options)
                    self.assertEqual(caught.exception.code, 2)
                    self.assertNotIn("private", err.getvalue())
                    self.assertIn("--", err.getvalue())
                    if "--inspect" not in options:
                        self.assertIn('connect.py --inspect "我的游戏.html"', err.getvalue())
                        self.assertIn("沿用原作", err.getvalue())
                        self.assertNotIn("--preview-goal 5", err.getvalue())
                        self.assertNotIn("--preview-threshold 0.84", err.getvalue())
                    if options[-1] in ("84", "84%"):
                        self.assertIn("84% 填 0.84", err.getvalue())
            read.assert_not_called()
            probe.assert_not_called()

    def test_exact_thresholds_and_legacy_pages_share_only_verified_settings(self):
        for template in projects.TITLES:
            head, tail = projects._template(template)
            for level, text in ((0.84, "84%"), (0.818, "81.8%"), (0.8400001, "84.00001%"),
                                (0.8400000000000001, "84.00000000000001%"), (5e-324, "5E-322%"),
                                (0.85201, "85.201%"), (0.852000001, "85.2000001%")):
                with self.subTest(template=template, level=level):
                    config = projects._config(template, {"title": "percent(threshold)", "threshold": level})
                    raw = projects._payload("sail", template, config)
                    legacy = head + raw + tail
                    current = projects._render("sail", template, config)
                    same = level in (0.84, 0.818) or (level == 0.85201 and template == "lighthouse")
                    self.assertEqual(current == legacy, same)
                    for page in (legacy, current):
                        self.file.write_bytes(page)
                        game = connect.inspect_game(self.file)
                        self.assertIn("门槛 " + text + " ·", game.summary)
                        self.assertEqual(game.title, "percent(threshold)")
                        with redirect_stdout(StringIO()) as log:
                            connect.show_report(game, show_settings=True)
                        values = [line.removeprefix("原作门槛（threshold） ") for line in log.getvalue().splitlines()
                                  if line.startswith("原作门槛（threshold） ")]
                        self.assertEqual(values, [] if level == 0.84 else [str(level)])
                        self.assertEqual(game.page, current)
                        self.assertEqual(self.file.read_bytes(), page)
                        game.verify()
                        if level == 0.84 or level == 0.8400001:
                            result = "第 26 秒达标" if level == 0.84 else "仅得 4 星"
                            self.assertEqual(dict(game.forecast)["综合"], result)
                    if not same:
                        self.file.write_bytes(current.replace(b"maximumSignificantDigits:17",
                                                              b"maximumSignificantDigits:15", 1))
                        with self.assertRaises(connect.InvalidGame):
                            connect.inspect_game(self.file)

    def test_mistaken_inputs_have_private_actionable_hints_and_never_probe(self):
        cases = {
            "Lab.html": "作品工坊",
            "MyNur-Lab-0.3.2.html": "下载作品",
            "00-Start.html": "Lab.html",
            "Replay.html": "Lab.html",
            "课程 (2).ZIP": "解压",
            "MyNur-Classroom-0.3.3-rc.1.zip": "Lab.html",
            "MyNur-Students-0.3.3-rc.1 (2).zip": "Lab.html",
            "MyNur-Games-0.3.3-rc.1.zip": "index.html",
            "从这里开始.html": "合集首页",
            "从这里开始 (2).HTML": "作品工坊",
            "Lab (2).html": "作品工坊",
            "00-Start (12).html": "Lab.html",
            "Replay (2).html": "Lab.html",
            "Lab (copy).html": "校验",
            "从这里开始 (2a).html": "校验",
            "notes.html": "校验",
            "moved.html": "移动",
        }
        with patch.object(connect, "list_sources") as probe, patch.object(connect, "GameServer") as host:
            for filename, hint in cases.items():
                with self.subTest(filename=filename):
                    path = self.root / filename
                    if filename != "moved.html":
                        path.write_bytes(b"<html>private-marker</html>")
                    code, log = self.run_cli("--inspect", str(path))
                    self.assertEqual(code, 1)
                    self.assertIn(hint, log)
                    if filename in ("Lab.html", "Replay.html", "00-Start.html"):
                        self.assertIn("若是", log)
                        self.assertIn("损坏", log)
                    self.assertNotIn("private-marker", log)
            probe.assert_not_called()
            host.assert_not_called()

    def test_parent_paths_and_renamed_directories_offer_a_safe_retry(self):
        folder = (self.root / "speed").rename(self.root / "renamed")
        page = folder / "index.html"
        parent_path = folder / ".." / folder.name / page.name
        paths = [parent_path, parent_path.parent]
        if sys.platform == "win32":
            paths.extend(self.root / name / "index.html" for name in ("bad?", "bad.", "NUL"))
        for path in paths:
            code, log = self.run_cli("--inspect", str(path))
            self.assertEqual(code, 1)
            self.assertIn("完整本地路径", log)
            self.assertNotIn(connect.BAD_GAME, log)
        code, log = self.run_cli("--inspect", str(folder))
        self.assertEqual(code, 1)
        self.assertIn("直接选择其中的原版 index.html", log)
        self.assertNotIn("完整本地路径", log)
        with patch.object(connect, "list_sources") as probe:
            code, log = self.run_cli("--text", answers=[str(parent_path), str(folder), str(page), ""])
            self.assertEqual(code, 0)
            for phrase in ("完整本地路径", "index.html", "河湾赛车"):
                self.assertIn(phrase, log)
            probe.assert_not_called()

    def test_single_game_hint_does_not_change_project_or_html_validation(self):
        downloads = self.root / "downloads"
        downloads.mkdir()
        original = self.file.read_bytes()
        self.assertEqual(connect.inspect_game(self.root / "speed").page, original)
        for name in ("speed", "我的游戏", "speed.htm", "speed.html.txt", "speed.zip"):
            with self.subTest(name=name):
                path = downloads / name
                path.write_bytes(original)
                code, log = self.run_cli("--inspect", str(path))
                self.assertEqual(code, 1)
                self.assertIn(".html 结尾", log)
                if name in ("speed.htm", "speed.zip"):
                    for hint in ("单个游戏文件", "可信", "课堂", "学生包", "Lab.html", "下载作品", "index.html"):
                        self.assertIn(hint, log)
                    if name == "speed.zip":
                        self.assertIn("完整解压", log)
                self.assertNotIn(str(downloads), log)
        with patch.object(projects, "_load") as load:
            with self.assertRaises(connect.InvalidGame):
                connect.inspect_game(downloads / "nul")
            load.assert_not_called()
        html = downloads / "speed.HTML"
        html.hardlink_to(self.file)
        with self.assertRaises(connect.InvalidGame):
            connect.inspect_game(html)
        html.unlink()
        html.write_bytes(original + b"changed")
        self.assertEqual(self.run_cli("--inspect", str(html)), (1, connect.BAD_GAME + "\n"))
        html.write_bytes(original)
        self.assertEqual(connect.inspect_game(html).page, original)

    def test_download_names_only_affect_hints_after_validation(self):
        for template in ("lighthouse", "racer"):
            game = "mynur-" + template
            projects.run_tool(self.root, "create_project", {"project_id": game, "template_id": template})
            original = (self.root / game / "index.html").read_bytes()
            for name in ("Lab.html", "Lab (2).html", "从这里开始 (2).html", "00-Start.html",
                         "Replay (2).html", f"{game}-1a23bc45.html", f"{game}-1a23bc45 (2).html"):
                with self.subTest(template=template, name=name):
                    copy = self.root / name
                    copy.write_bytes(original)
                    self.assertEqual(connect.inspect_game(copy).page, original)
                    self.assertEqual(copy.read_bytes(), original)

    def test_unquoted_arguments_do_not_echo_a_local_path(self):
        err = StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit) as caught:
            connect.main(["--inspect", "my", "private-marker/file.html"])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("双引号", err.getvalue())
        self.assertNotIn("private-marker", err.getvalue())

    def test_retry_a_bad_paste_then_cancel_before_discovery(self):
        with patch.object(connect, "list_sources") as probe, patch.object(connect, "GameServer") as host:
            answers = [str(self.root / "missing.html"), f'"{self.file}"', ""]
            status, log = self.run_cli("--text", answers=answers)
            self.assertEqual(status, 0)
            self.assertIn(connect.MISSING_GAME, log)
            self.assertIn("河湾赛车", log)
            probe.assert_not_called()
            host.assert_not_called()

    def test_pasted_chinese_quotes_require_a_retry_without_guessing_the_path(self):
        with patch.object(connect, "inspect_game", wraps=connect.inspect_game) as read, \
                patch.object(connect, "list_sources") as probe:
            answers = [f"“{self.file}”", f"「{self.file}」", f"'{self.file}'", ""]
            status, log = self.run_cli("--text", answers=answers)
            self.assertEqual(status, 0)
            self.assertEqual(log.count("中文引号"), 2)
            self.assertNotIn(connect.SINGLE_GAME_HINT, log)
            self.assertIn("河湾赛车", log)
            read.assert_called_once_with(str(self.file))
            probe.assert_not_called()

    def test_redirected_paths_accept_utf8_or_the_local_windows_encoding(self):
        redirected = """
import runpy, sys
sys.stdin.reconfigure(encoding="cp1252")
sys.argv = [sys.argv[1], "--text"]
runpy.run_path(sys.argv[0], run_name="__main__")
"""
        cmd = [sys.executable, "-IBS", "-c", redirected, ROOT / "connect.py"]
        for name, encoding in ((self.file.name, "utf-8"), (self.file.name, "utf-8-sig"),
                               ("Café (2).html", "cp1252")):
            with self.subTest(encoding=encoding):
                path = self.root / name
                if path != self.file:
                    shutil.copyfile(self.file, path)
                replies = f'"{name}"\r\n\r\n'.encode(encoding)
                proc = subprocess.run(cmd, cwd=self.root, input=replies, capture_output=True, timeout=10)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(proc.stderr, b"")
                report = proc.stdout.decode("utf-8")
                self.assertIn("河湾赛车", report)
                self.assertIn("已退出", report)
                self.assertNotIn("配色", report)
                self.assertNotIn(name, report)
        bad = subprocess.run(cmd, cwd=self.root, input=b"private-marker-\x81.html\n",
                             capture_output=True, timeout=10)
        self.assertEqual(bad.returncode, 1)
        self.assertIn("UTF-8", bad.stderr.decode("utf-8"))
        self.assertNotIn(b"private-marker", bad.stderr + bad.stdout)

    def test_moved_game_stops_before_discovery(self):
        def move_then_confirm(prompt):
            self.file.rename(self.root / "moved.html")
            return "1"

        with patch.object(connect, "list_sources") as probe:
            code, log = self.run_cli("--text", str(self.file), answers=move_then_confirm)
            self.assertEqual(code, 1)
            self.assertIn(connect.CHANGED_GAME, log)
            probe.assert_not_called()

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

    def test_busy_game_can_be_retried_without_looking_up_sources_or_binding(self):
        import errno
        from contextlib import ExitStack
        with patch.dict(sys.modules, {"tkinter": Mock()}):
            import connect_ui

        picker = connect_ui.Picker.__new__(connect_ui.Picker)
        picker.game = chosen = connect.inspect_game(self.file)
        picker.review, picker.session = Mock(), ExitStack()
        picker.message, picker.go, picker.view = Mock(), Mock(), Mock()
        for error in (OSError(errno.EACCES, "private-marker", str(self.file)),
                      OSError(errno.EBUSY, "private-marker", str(self.file)),
                      PermissionError(errno.EACCES, "locked during read")):
            with self.subTest(error=error), patch.object(projects, "load_game", side_effect=error), \
                    patch.object(connect_ui, "Thread") as thread, \
                    patch.object(play_live.ThreadingHTTPServer, "__init__") as bind:
                self.assertEqual(self.run_cli("--inspect", str(self.file)), (1, connect.UNREADABLE_GAME + "\n"))
                picker.scan()
                picker.review.assert_called_with(connect.UNREADABLE_GAME, retry=True)
                self.assertIs(picker.game, chosen)
                picker.launch(demo_source(), "CH1")
                self.assertEqual(picker.message.configure.call_args.kwargs["text"], connect.UNREADABLE_GAME)
                self.assertIs(picker.game, chosen)
                thread.assert_not_called()
                bind.assert_not_called()
        chosen.verify()
        with patch.object(play_live.ThreadingHTTPServer, "__init__", side_effect=PermissionError("private-bind")):
            picker.launch(demo_source(), "CH1")
            self.assertIn("回环", picker.message.configure.call_args.kwargs["text"])

    def test_file_dialog_error_keeps_selection_and_allows_retry_without_echoing_paths(self):
        with patch.dict(sys.modules, {"tkinter": Mock()}):
            import connect_ui

        picker = connect_ui.Picker.__new__(connect_ui.Picker)
        picker.game = None
        picker.root, picker.review, picker.back = Mock(), Mock(), Mock()
        with patch.object(connect_ui.tk, "TclError", RuntimeError), \
                patch.object(connect_ui.filedialog, "askopenfilename", side_effect=[
                    RuntimeError("private-marker"), str(self.file), OSError("private-marker"), "",
                ]):
            picker.browse()
            self.assertIn("重试", picker.review.call_args.args[0])
            picker.browse()
            chosen = picker.game
            self.assertIsNotNone(chosen)
            picker.browse()
            self.assertIn("未更换作品", picker.review.call_args.args[0])
            picker.back.focus_set.assert_called_once()
            picker.browse()
            self.assertIs(picker.game, chosen)
            self.assertNotIn("private-marker", str(picker.review.call_args_list))

    def test_offline_cancel_and_reselection_do_not_require_the_live_receiver(self):
        with patch.dict(sys.modules, {"tkinter": Mock()}):
            import connect_ui

        picker = connect_ui.Picker.__new__(connect_ui.Picker)
        picker.root, picker.review, picker.back = Mock(), Mock(), Mock()
        picker.game = original = connect.inspect_game(self.file)
        missing = projects.ToolError("bridge_unavailable", "private-marker")
        with patch.object(connect, "read_bridge", side_effect=missing) as bridge, \
                patch.object(connect_ui.tk, "TclError", RuntimeError), \
                patch.object(connect_ui.filedialog, "askopenfilename", side_effect=["", OSError()]):
            picker.browse()
            picker.review.assert_not_called()
            picker.browse()
            picker.select(self.root / "wrong.html")
            self.assertIs(picker.game, original)
            bridge.assert_not_called()
            with self.assertRaises(connect.InvalidGame) as caught:
                original.verify()
            self.assertEqual(str(caught.exception), connect.INCOMPLETE)

    def test_cancel_or_dialog_error_discards_missing_or_replaced_game(self):
        with patch.dict(sys.modules, {"tkinter": Mock()}):
            import connect_ui

        picker = connect_ui.Picker.__new__(connect_ui.Picker)
        picker.root, picker.review, picker.back = Mock(), Mock(), Mock()
        original = connect.inspect_game(self.file)
        projects.run_tool(self.root, "create_project", {"project_id": "other"})
        other = (self.root / "other" / "index.html").read_bytes()
        with patch.object(connect_ui.tk, "TclError", RuntimeError), \
                patch.object(connect_ui, "inspect_game") as select, patch.object(connect_ui, "discover") as scan:
            for response in ("", OSError("private-marker")):
                for replacement in (None, other):
                    self.file.write_bytes(original.page)
                    picker.game = original
                    if replacement is None:
                        self.file.unlink()
                    else:
                        self.file.write_bytes(replacement)
                    picker.review.reset_mock()
                    with patch.object(connect_ui.filedialog, "askopenfilename", side_effect=[response]):
                        picker.browse()
                    self.assertIsNone(picker.game)
                    picker.review.assert_called_once_with("上次选择已失效。" + connect.CHANGED_GAME)
            picker.back.focus_set.assert_not_called()
            select.assert_not_called()
            scan.assert_not_called()

    def test_return_to_review_rechecks_the_file_without_discovery(self):
        with patch.dict(sys.modules, {"tkinter": Mock()}):
            import connect_ui

        picker = connect_ui.Picker.__new__(connect_ui.Picker)
        picker.game = original = connect.inspect_game(self.file)
        picker.session, picker.review, picker.back = Mock(), Mock(), Mock()
        with patch.object(connect, "read_bridge") as bridge, patch.object(connect_ui, "discover") as scan:
            picker._return_to_review()
            picker.review.assert_called_once_with("")
            picker.back.focus_set.assert_not_called()
            with patch.object(projects, "validated_page", side_effect=projects.ToolError("game_busy", "private")):
                picker._return_to_review()
            self.assertIs(picker.game, original)
            self.assertIn(connect.UNREADABLE_GAME, picker.review.call_args.args[0])
            picker.back.focus_set.assert_called_once()
            self.file.unlink()
            picker._return_to_review()
            self.assertIsNone(picker.game)
            self.assertIn(connect.CHANGED_GAME, picker.review.call_args.args[0])
            bridge.assert_not_called()
            scan.assert_not_called()

    def test_failed_replacement_keeps_only_a_still_valid_or_busy_selection(self):
        with patch.dict(sys.modules, {"tkinter": Mock()}):
            import connect_ui

        picker = connect_ui.Picker.__new__(connect_ui.Picker)
        picker.game = chosen = connect.inspect_game(self.file)
        picker.root, picker.review, picker.back = Mock(), Mock(), Mock()
        wrong = self.root / "speed" / self.file.name
        wrong.write_bytes(b"truncated")
        with patch.object(connect_ui.filedialog, "askopenfilename", side_effect=["", str(wrong)]):
            picker.browse()
            picker.review.assert_not_called()
            picker.browse()
        self.assertIs(picker.game, chosen)
        picker.back.focus_set.assert_called_once()
        with patch.object(connect.Game, "verify_page", side_effect=connect.Notice(connect.UNREADABLE_GAME)):
            picker.select(wrong)
        self.assertIs(picker.game, chosen)
        self.assertIn(connect.UNREADABLE_GAME, picker.review.call_args.args[0])
        self.file.rename(self.root / "moved.html")
        picker.select(wrong)
        self.assertIsNone(picker.game)
        self.assertIn(connect.CHANGED_GAME, picker.review.call_args.args[0])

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

    def test_offline_review_identifies_the_file_without_defaulting_to_discovery(self):
        with patch.dict(sys.modules, {"tkinter": Mock()}):
            import connect_ui

        picker = connect_ui.Picker.__new__(connect_ui.Picker)
        picker.game = connect.inspect_game(self.file)
        picker.frame, picker.session, picker.scan = Mock(), Mock(), Mock()
        picker.pad, picker.width, picker.heading, picker.small = 18, 440, None, ("sans", 10)
        picker.body = picker.emphasis = None
        picker.reset, picker.label, picker.actions, picker._forecast = Mock(), Mock(), Mock(), Mock()
        picker.label.return_value.winfo_reqheight.side_effect = (20, 40)
        with patch.object(connect_ui, "tk"), patch.object(connect_ui, "ttk") as ttk:
            picker.review()
        picker.reset.assert_called_once_with("离线核对完成", note="")
        labels = [call.args[0] for call in picker.label.call_args_list]
        self.assertTrue(any(text.endswith(self.file.name) for text in labels))
        picker.filename.configure.assert_called_with(text="所选文件  " + self.file.stem + "\n.html")
        self.assertNotIn(str(self.root), "".join(labels))
        self.assertTrue(any("可选" in text for text in labels))
        self.assertIs(ttk.Button.call_args.kwargs["command"], picker.scan)
        picker.scan.assert_not_called()
        picker.actions.assert_called_once_with("完成并关闭", picker.close, "换个游戏", picker.browse)
        self.assertTrue(any(text.endswith(" · 极光") for text in labels))

        # An unsuccessful explicit search offers retry, not exit or an automatic rescan.
        picker.review(connect.NO_SOURCES, retry=True)
        picker.actions.assert_called_with("重新查找", picker.scan, "返回核对", picker._return_to_review)
        picker.scan.assert_not_called()

    def test_review_theme_follows_verified_page_not_a_replacement_file(self):
        with patch.dict(sys.modules, {"tkinter": Mock()}):
            import connect_ui

        first = connect.inspect_game(self.file)
        config = projects._config("racer", {"title": first.title, "palette": "sunset"})
        self.file.write_bytes(projects._render("speed", "racer", config))
        second = connect.inspect_game(self.file)
        self.assertEqual((first.title, first.summary), (second.title, second.summary))
        self.assertEqual(connect_ui._review_summary(first), first.summary + " · 极光")
        self.assertEqual(connect_ui._review_summary(second), second.summary + " · 晚霞")
        preview = connect.inspect_game(self.file, preview={"goal": 6})
        self.assertEqual(preview.palette, "sunset")
        self.assertEqual((first.template, preview.template), ("racer", "racer"))
        fields = (first.path, first.page, first.title, first.summary, first.forecast)
        old = connect.Game(*fields, preview.preview_summary, preview.preview_forecast)
        self.assertEqual((old.preview_summary, old.preview_forecast), (preview.preview_summary, preview.preview_forecast))
        for game in (old, connect.Game(*fields), connect.Game(*fields, palette="unknown", template="other")):
            self.assertEqual(connect_ui._review_summary(game), first.summary)
            self.assertEqual({name: result for _, name, result in connect_ui._review_forecast(game)},
                             dict(first.forecast))

    def test_display_filename_keeps_download_suffix_and_removes_controls(self):
        with patch.dict(sys.modules, {"tkinter": Mock()}):
            import connect_ui

        name = "工坊" * 70 + "\n\u202e (2).HTML"
        shown = connect_ui._game_filename(self.root / name)
        self.assertTrue(shown.endswith(" (2).HTML"))
        self.assertTrue(shown.isprintable())
        self.assertNotIn(str(self.root), shown)
        self.assertEqual(connect_ui._game_filename(self.root / "speed"), "index.html")

    def test_lab_open_failure_offers_manual_retry_without_exposing_a_path(self):
        with patch.dict(sys.modules, {"tkinter": Mock()}):
            import connect_ui

        lab = self.root / "MyNur-Lab-private-marker.html"
        lab.write_text("offline", encoding="utf-8")
        picker = connect_ui.Picker.__new__(connect_ui.Picker)
        picker.game = None
        picker.session, picker.reset, picker.label, picker.actions = Mock(), Mock(), Mock(), Mock()
        picker.heading, picker.small, picker.pad = None, None, 18
        picker.emphasis = None
        with patch.object(connect_ui, "__file__", str(self.root / "connect_ui.py")), \
                patch.object(connect_ui.webbrowser, "open") as browser:
            picker.review()
            labels = [call.args[0] for call in picker.label.call_args_list]
            self.assertTrue(any("index.html" in text for text in labels))
            self.assertTrue(any("MyNur-Lab" in text for text in labels))
            self.assertTrue(any("下载作品" in text for text in labels))
            self.assertNotIn("还没有游戏", "".join(labels))
            self.assertNotIn("private-marker", "".join(labels))
            picker.label.reset_mock()
            with patch.object(connect_ui.Path, "glob", return_value=[]):
                picker.review()
                picker.actions.assert_called_with("选择游戏 HTML", picker.browse)
                labels = [call.args[0] for call in picker.label.call_args_list]
                self.assertNotIn("MyNur-Lab", "".join(labels))
                self.assertTrue(any("还没有游戏" in text and "下载作品" in text for text in labels))
            picker.review()
            for result in (False, OSError("private-marker"), connect_ui.webbrowser.Error("private-marker"), True):
                picker.reset.reset_mock()
                self.assertEqual(picker.actions.call_args.args[2], "打开作品工坊")
                browser.side_effect = [result]
                picker.actions.call_args.args[3]()
                browser.assert_called_once_with(lab.as_uri())
                browser.reset_mock()
                if result is True:
                    picker.reset.assert_not_called()
                else:
                    note = picker.reset.call_args.kwargs["note"]
                    self.assertIn("双击 MyNur-Lab-*.html", note)
                    self.assertNotIn("private-marker", note)
                    self.assertNotIn(str(self.root), note)

    def test_unavailable_window_offers_offline_options_without_echoing_the_game_path(self):
        gui = Mock()
        gui.run.return_value = False
        with patch.object(connect, "text_mode") as text:
            for module in (None, gui):
                with patch.dict(sys.modules, {"connect_ui": module}):
                    status, message = self.run_cli("--gui", str(self.file))
                self.assertEqual(status, 1)
                self.assertNotIn(self.file.name, message)
                self.assertIn("双击游戏 HTML", message)
                self.assertIn("含 connect.py 的文件夹", message)
                self.assertIn('--inspect "我的游戏.html"', message)
                self.assertIn("--text", message)
            text.assert_not_called()

    def test_interactive_fallback_explains_which_file_to_check_before_any_lookup(self):
        output = StringIO()
        with patch.dict(sys.modules, {"connect_ui": None}), patch.object(sys, "stdin") as stream, \
                patch("builtins.input", side_effect=[str(self.file), ""]), redirect_stdout(output), \
                patch.object(connect, "list_sources") as lookup:
            stream.isatty.return_value = True
            self.assertEqual(connect.main([]), 0)
            lookup.assert_not_called()
        self.assertIn("工坊下载的游戏 HTML", output.getvalue())
        self.assertIn("index.html", output.getvalue())
        self.assertIn("合成试跑", output.getvalue())
        self.assertNotIn(str(self.root), output.getvalue())

    def test_windowless_python_tries_the_gui_without_falling_back_to_input(self):
        gui = Mock()
        with patch.multiple(sys, stdin=None, stdout=None, stderr=None), \
                patch.dict(sys.modules, {"connect_ui": gui}), patch.object(connect, "text_mode") as text:
            gui.run.return_value = True
            self.assertEqual(connect.main([]), 0)
            gui.run.assert_called_once_with(None)
            gui.run.reset_mock()
            gui.run.return_value = False
            self.assertEqual(connect.main([str(self.file)]), 1)
            gui.run.assert_called_once_with(str(self.file))
            self.assertEqual(connect.main(["--text"]), 1)
            gui.run.assert_called_once_with(str(self.file))
            sys.modules["connect_ui"] = None
            self.assertEqual(connect.main([]), 1)
            text.assert_not_called()

    def test_closed_stdin_with_an_output_stream_needs_explicit_gui(self):
        gui = Mock()
        with patch.dict(sys.modules, {"connect_ui": gui}), patch.object(connect, "text_mode") as text:
            for out, err in ((StringIO(), StringIO()), (StringIO(), None), (None, StringIO())):
                with patch.multiple(sys, stdin=None, stdout=out, stderr=err):
                    self.assertEqual(connect.main([]), 0)
                    self.assertIn("--inspect", (out or err).getvalue())
                    self.assertEqual(connect.main(["--text"]), 1)
            gui.run.assert_not_called()
            with patch.object(sys, "stdin", None):
                self.assertEqual(connect.main(["--gui"]), 0)
            gui.run.assert_called_once_with(None)
            text.assert_not_called()

    def test_interactive_stdin_still_tries_the_gui(self):
        gui = Mock()
        with patch.dict(sys.modules, {"connect_ui": gui}), patch.object(sys, "stdin") as stream:
            stream.isatty.return_value = True
            self.assertEqual(connect.main([]), 0)
            gui.run.assert_called_once_with(None)

    def test_redirected_stdin_without_a_mode_prints_help_without_opening_a_window(self):
        gui = Mock()
        with patch.dict(sys.modules, {"connect_ui": gui}), patch.object(connect, "text_mode") as text:
            code, log = self.run_cli()
            self.assertEqual(code, 0)
            self.assertIn("--inspect", log)
            self.assertIn("离线试玩", log)
            gui.run.assert_not_called()
            text.assert_not_called()

    def test_missing_gui_entry_point_is_reported_without_opening_a_window(self):
        (self.root / "connect_ui.py").write_bytes(b"def other(): pass\n")
        for name in ("requirements-live.txt", "live.js"):
            shutil.copy(ROOT / name, self.root)
        with patch.object(connect, "ROOT", self.root), patch.dict(sys.modules, {"connect_ui": object()}):
            for mode in ("--check", "--gui"):
                self.assertEqual(self.run_cli(mode), (1, connect.INCOMPLETE + "\n"))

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
