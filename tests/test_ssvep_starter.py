# SPDX-License-Identifier: Apache-2.0
"""Launch a standalone copy with no installed packages, hardware or network."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from textwrap import dedent
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ssvep.settings import normalize
from ssvep.synthetic import SCENARIOS, run_demo
from starter.main import _status


ROOT = Path(__file__).resolve().parents[1]


class StarterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.outside = Path(temp.name)
        self.project = self.outside / "独立 demo"
        (self.project / "ssvep").mkdir(parents=True)
        for name in ("main.py", "controls.py", "selftest.py"):
            shutil.copyfile(ROOT / "starter" / name, self.project / name)
        for path in (ROOT / "ssvep").glob("*.py"):
            shutil.copyfile(path, self.project / "ssvep" / path.name)
        shutil.copyfile(ROOT / "mynur_signal.py", self.project / "mynur_signal.py")
        self.write("pylsl.py", 'raise AssertionError("Unexpected LSL access")')
        self.configure()

    def write(self, name, content):
        (self.project / name).write_text(dedent(content), encoding="utf-8")

    def configure(self, **options):
        self.config = normalize(options)
        self.write("config.json", json.dumps(self.config))

    def launch(self, *args, entry="main.py", expected=0):
        result = subprocess.run(
            [sys.executable, "-I", "-S", str(self.project / entry), *args],
            cwd=self.outside, capture_output=True, encoding="utf-8", timeout=20,
        )
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        if not expected:
            self.assertEqual(result.stderr, "")
        self.assertFalse(list(self.project.rglob("__pycache__")))
        return result

    def test_default_grid_moves_once_per_target_from_another_directory(self):
        self.write("ssvep/live.py", 'raise AssertionError("No live input in the demo")')
        text = self.launch().stdout
        self.assertIn("合成演示", text)
        self.assertIn("left → right → up → down", text)
        self.assertIn("先进入项目目录，再运行 python main.py --scenario dropout", text)
        boards = [line.strip() for line in text.splitlines() if line.strip().startswith("|")]
        self.assertEqual(len(boards), 25)
        positions = []
        for i in range(0, len(boards), 5):
            cells = " ".join(boards[i:i + 5]).replace("|", "").split()
            self.assertEqual(len(cells), 25)
            self.assertEqual(cells.count("@"), 1)
            positions.append(divmod(cells.index("@"), 5))
        self.assertEqual(positions, [(2, 2), (2, 1), (2, 2), (1, 2), (2, 2)])

    def test_utf8_output_and_single_config_bom_with_legacy_redirected_stdio(self):
        cfg = self.project / "config.json"
        cfg.write_text(json.dumps(self.config), encoding="utf-8-sig")
        for script, expected in (("main.py", "合成演示"), ("selftest.py", "自检通过")):
            result = subprocess.run(
                [sys.executable, "-S", str(self.project / script)], cwd=self.outside,
                env={**os.environ, "PYTHONIOENCODING": "cp1252"}, capture_output=True, timeout=20,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(expected, result.stdout.decode("utf-8"))

    def test_jsonl_matches_every_controller_frame_and_selftest_ignores_user_code(self):
        self.write("controls.py", 'raise AssertionError("User controls must stay unloaded")')
        self.write("mynur_signal.py", 'raise AssertionError("No live input in offline mode")')
        for scenario in SCENARIOS:
            with self.subTest(scenario=scenario):
                result = self.launch("--scenario", scenario, "--jsonl")
                frames = [json.loads(line) for line in result.stdout.splitlines()]
                self.assertEqual(frames, run_demo(self.config, scenario))
                for frame in frames:
                    self.assertEqual(set(frame), {"command", "state", "candidate", "score", "margin", "scores", "streak"})
        self.assertIn("自检通过", self.launch(entry="selftest.py").stdout)

    def test_console_displays_custom_names_and_thresholds_can_suppress_actions(self):
        self.configure(adapter="console", commands=["next_page", "undo-1"], frequencies_hz=[9, 11])
        text = self.launch().stdout
        self.assertIn("输出   next_page", text)
        self.assertIn("输出   undo-1", text)
        self.assertNotIn("@", text)
        self.configure(min_score=1)
        self.assertIn("共发出 0 条命令", self.launch().stdout)
        self.assertIn("当前配置的合成结果", self.launch(entry="selftest.py", expected=1).stdout)

    def test_near_threshold_output_names_failed_checks(self):
        def status(state, score, margin):
            return _status(dict(state=state, score=score, margin=margin), self.config, "sequence")

        self.assertIn("分差 0.100012", status("active", 0.78, 0.100011846))
        low = status("uncertain", 0.78, 0.099931565)
        self.assertIn("分差 0.099932", low)
        self.assertIn("分差低于 0.1", low)
        self.assertNotIn("得分低于", low)
        both = status("uncertain", 0.54999999, 0.09999999)
        self.assertIn("得分低于 0.55、分差低于 0.1", both)
        self.assertIn("0.54999999", both)
        self.assertIn("0.09999999", both)
        self.config["min_margin"] = 0.6
        self.assertIn("分差略低于 0.6（显示值已舍入）", status("uncertain", 0.601, 0.6))

    def test_reader_counts_commands_even_at_page_boundary(self):
        reader = ROOT / "examples" / "reader"
        self.configure(**json.loads((reader / "config.json").read_text(encoding="utf-8")))
        self.write("controls.py", (reader / "controls.py").read_text(encoding="utf-8") + "\nSTART_PAGE = 1\n")
        text = self.launch().stdout
        self.assertIn("已到第一页", text)
        self.assertIn("共发出 2 条命令。previous → next", text)

    def test_invalid_config_fails_before_loading_controls_or_discovering_sources(self):
        self.write("controls.py", 'raise AssertionError("Unexpected control initialization")')
        self.write("config.json", '{"step_s": 0.5, "step_s": 1}')
        for args in ((), ("--live", "fake"), ("--jsonl",)):
            result = self.launch(*args, expected=2)
            self.assertIn("config.json", result.stderr)
            self.assertEqual(result.stdout, "")
        self.assertIn("自检未通过", self.launch(entry="selftest.py", expected=1).stderr)

    def test_config_diagnostics_match_in_all_entry_points_without_echoing_input(self):
        shutil.copyfile(ROOT / "starter/experiment.py", self.project / "experiment.py")
        path = self.project / "config.json"
        cases = (
            (None, "缺少 config.json"),
            (b"\x80", "UTF-8"),
            (b'{\n  "secret-key": }', "第 2 行第 17 列"),
            (b'{"secret-key":"secret-value"}', "未知字段"),
            (b'{"source_id":"secret-value"}', "source_id"),
            (b'{"channels":["secret-value","secret-value"]}', "不能重复"),
            (b'{"window_s":0}', "window_s"),
            (b'{"harmonics":2,"harmonics":1}', "harmonics 重复"),
        )
        for payload, hint in cases:
            with self.subTest(hint=hint):
                if payload is None:
                    path.unlink()
                else:
                    path.write_bytes(payload)
                check = self.launch("--json", entry="selftest.py", expected=1)
                message = json.loads(check.stdout)["error"]
                self.assertIn(hint, message)
                self.assertNotIn("secret-", message)
                self.assertNotIn(str(self.project), message)
                self.assertEqual(check.stderr, "")
                for entry, args in (("main.py", []), ("experiment.py", ["check", "--source-id", "local"])):
                    run = self.launch(*args, entry=entry, expected=2)
                    self.assertIn(message, run.stderr)
                    self.assertNotIn(str(self.project), run.stderr)
                    self.assertNotIn("secret-", run.stderr)
                    self.assertEqual(run.stdout, "")

    def test_explicit_modes_are_mutually_exclusive_and_do_not_auto_select(self):
        for args in (("--live", "  "), ("--li", "fake"), ("--list-sources", "--live", "fake"),
                     ("--scenario", "sequence", "--live", "fake"), ("--list-sources", "--scenario", "idle"),
                     ("--list-sources", "--jsonl")):
            with self.subTest(args=args):
                self.assertEqual(self.launch(*args, expected=2).stdout, "")
        self.write("controls.py", 'raise AssertionError("No controls while listing or exporting")')
        self.write("mynur_signal.py", """
            def list_sources():
                return [{"source_id": "test-id", "channels": ["CH1", "CH2"], "rate_hz": 250}]
        """)
        sources = json.loads(self.launch("--list-sources").stdout)
        self.assertEqual(sources[0]["source_id"], "test-id")
        self.write("ssvep/live.py", """
            from .synthetic import steps

            def live_steps(config, source_id):
                if source_id != "test-id":
                    raise ValueError("Wrong source " + source_id)
                yield from steps(config, "dropout")
        """)
        result = self.launch("--live", "test-id", "--jsonl")
        self.assertEqual([json.loads(line) for line in result.stdout.splitlines()], run_demo(self.config, "dropout"))
        failed = self.launch("--live", "unknown-id", "--jsonl", expected=1)
        self.assertNotIn("unknown-id", failed.stderr)
        self.assertEqual(failed.stdout, "")

    def test_replacing_only_controls_gets_events_and_releases_on_failure_or_interrupt(self):
        for failure, status in (("pass", 0), ("raise RuntimeError()", 1), ("raise KeyboardInterrupt()", 130)):
            with self.subTest(failure=failure):
                self.write("controls.py", f"""
                    class Control:
                        def __init__(self, config):
                            self.allowed = config["commands"]
                        def on_command(self, command):
                            assert command in self.allowed
                            print("EVENT", command)
                            {failure}
                        def on_neutral(self):
                            print("NEUTRAL")
                        def close(self):
                            print("CLOSED")
                """)
                result = self.launch("--scenario", "dropout", expected=status)
                events = [line for line in result.stdout.splitlines() if line.startswith(("EVENT", "NEUTRAL", "CLOSED"))]
                self.assertEqual(events[0], "NEUTRAL")
                self.assertEqual(events[-2:], ["NEUTRAL", "CLOSED"])
                actions = [line for line in events if line.startswith("EVENT")]
                self.assertEqual(actions, ["EVENT left"] if status else ["EVENT left", "EVENT right"])
                if not status:
                    self.assertEqual(events[events.index("EVENT left") + 1], "NEUTRAL")

    def test_stream_closes_even_if_the_control_fails_during_cleanup(self):
        self.write("ssvep/live.py", """
            from .synthetic import steps

            def live_steps(config, source_id):
                try:
                    yield from steps(config)
                finally:
                    print("INPUT CLOSED")
        """)
        self.write("controls.py", """
            class Control:
                def __init__(self, config):
                    self.active = False
                def on_command(self, command):
                    self.active = True
                    raise RuntimeError("component unavailable")
                def on_neutral(self):
                    if self.active:
                        print("RELEASE")
                        raise RuntimeError("release failed")
                def close(self):
                    print("OUTPUT CLOSED")
        """)
        result = self.launch("--live", "test-id", expected=1)
        self.assertEqual(result.stdout.splitlines()[-3:], ["RELEASE", "OUTPUT CLOSED", "INPUT CLOSED"])
