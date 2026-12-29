# SPDX-License-Identifier: Apache-2.0
"""Assess the configured command policy using deterministic offline inputs only."""

from copy import deepcopy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ssvep import synthetic
from ssvep.settings import load_config, normalize


READER = load_config((ROOT / "examples/reader/config.json").read_text(encoding="utf-8"))


class AssessmentTests(unittest.TestCase):
    def check_success(self, cfg):
        original = deepcopy(cfg)
        result = synthetic.assess_controls(cfg)
        self.assertEqual(cfg, original)
        commands = normalize(cfg)["commands"]
        expected = {"sequence": commands, "idle": [], "dropout": commands[:2], "ambiguous": []}
        self.assertEqual(result, dict(passed=True, synthetic=True, scenarios={
            name: dict(passed=True, expected=items, commands=items, issues=[])
            for name, items in expected.items()
        }))

    def test_defaults_reader_and_reversed_order(self):
        self.check_success({})
        self.check_success(READER)
        self.check_success(dict(READER, commands=["next", "previous"], frequencies_hz=[12, 10]))
        self.check_success(dict(commands=["down", "up", "right", "left"]))

    def test_integer_sample_warmup_and_wide_input(self):
        # 1.08 / .12 rounds above nine. 100 / 29 needs four whole steps.
        for window, step, confirm in ((1.08, .12, 2), (1, .29, 5), (1, 1, 1)):
            with self.subTest(window=window, step=step, confirm=confirm):
                self.check_success(dict(sample_rate_hz=100, window_s=window, step_s=step,
                                        confirm_windows=confirm))
        self.check_success(dict(channels=[f"local-{i}" for i in range(8)], sample_rate_hz=500,
                                adapter="console", frequencies_hz=[8, 9, 10, 11, 12.5, 13],
                                commands=[f"action_{i}" for i in range(6)]))

    def test_suppressed_targets_fail_and_all_scenarios_still_run(self):
        cfg = dict(READER, min_score=1)
        result = synthetic.assess_controls(cfg)
        self.assertIs(result["passed"], False)
        self.assertEqual(list(result["scenarios"]), list(synthetic.SCENARIOS))
        for name, check in result["scenarios"].items():
            self.assertEqual(check["commands"], [])
            if name in ("sequence", "dropout"):
                self.assertEqual(check["expected"], ["previous", "next"])
                self.assertIs(check["passed"], False)
                self.assertIn("min_score", " ".join(check["issues"]))
            else:
                self.assertIs(check["passed"], True)

    def test_low_threshold_false_activations_are_reported(self):
        cfg = dict(min_score=0.001, min_margin=0.00001, confirm_windows=1)
        result = synthetic.assess_controls(cfg)
        self.assertIs(result["passed"], False)
        for name in ("idle", "ambiguous"):
            check = result["scenarios"][name]
            self.assertEqual(check["expected"], [])
            self.assertTrue(check["commands"])
            self.assertIs(check["passed"], False)
            self.assertIn("min_margin", " ".join(check["issues"]))

    def test_correct_counts_do_not_hide_bad_transitions(self):
        # Replay real controller frames with one isolated regression each.
        original = {name: synthetic.run_demo(READER, name) for name in synthetic.SCENARIOS}
        for name, index, change in (
            ("sequence", 5, dict(state="uncertain", candidate=None, streak=0)),
            ("dropout", 7, dict(score=0.9, scores=[0.9, 0.1])),
            ("dropout", 9, dict(state="confirming", candidate="next", streak=1)),
            ("dropout", 12, dict(state="warming", candidate=None, streak=0)),
            ("idle", 4, dict(state="invalid")),
            ("ambiguous", 4, dict(state="active")),
        ):
            with self.subTest(scenario=name, index=index):
                frames = deepcopy(original)
                frames[name][index].update(change)
                with patch.object(synthetic, "run_demo", side_effect=lambda _, key: frames[key]):
                    result = synthetic.assess_controls(READER)
                check = result["scenarios"][name]
                self.assertEqual(check["expected"], check["commands"])
                self.assertTrue(check["issues"])
                self.assertIs(check["passed"], False)
                self.assertIs(result["passed"], False)

    def test_detect_out_of_order_repeated_and_gap_events(self):
        original = {name: synthetic.run_demo(READER, name) for name in synthetic.SCENARIOS}
        for name, changes in (("sequence", {4: "next", 11: "previous"}),
                              ("sequence", {5: "previous"}), ("dropout", {6: "next"})):
            with self.subTest(scenario=name, changes=changes):
                frames = deepcopy(original)
                for index, command in changes.items():
                    frames[name][index]["command"] = command
                with patch.object(synthetic, "run_demo", side_effect=lambda _, key: frames[key]):
                    check = synthetic.assess_controls(READER)["scenarios"][name]
                self.assertNotEqual(check["expected"], check["commands"])
                self.assertIs(check["passed"], False)
                self.assertTrue(check["issues"])


class SelftestCliTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.project = self.root / "独立 reader"
        (self.project / "ssvep").mkdir(parents=True)
        shutil.copyfile(ROOT / "starter/selftest.py", self.project / "selftest.py")
        for module in ("__init__", "settings", "synthetic", "decision", "engine"):
            relative = f"ssvep/{module}.py"
            shutil.copyfile(ROOT / relative, self.project / relative)
        for module in ("controls.py", "main.py", "mynur_signal.py", "ssvep/live.py", "pylsl.py"):
            (self.project / module).write_text('raise AssertionError("unexpected import")', encoding="utf-8")
        self.cfg = dict(READER, channels=["local-demo-channel"])
        self.path = self.project / "config.json"
        self.configure()

    def configure(self, **options):
        self.cfg.update(options)
        self.path.write_text(json.dumps(self.cfg), encoding="utf-8-sig")

    def launch(self, *args, expected=0):
        proc = subprocess.run([sys.executable, "-I", "-S", str(self.project / "selftest.py"), *args],
                              cwd=self.root, capture_output=True, encoding="utf-8", timeout=20)
        combined = proc.stdout + proc.stderr
        self.assertEqual(proc.returncode, expected, combined)
        self.assertNotIn(str(self.root), combined)
        self.assertNotIn(self.cfg["channels"][0], combined)
        self.assertNotIn("left", combined)
        if "--json" in args or not expected:
            self.assertEqual(proc.stderr, "")
        self.assertFalse(list(self.root.rglob("__pycache__")))
        return proc

    def test_cli_reports_only_the_project_configuration(self):
        reply = self.launch()
        self.assertIn("previous → next", reply.stdout)
        self.assertIn("自检通过", reply.stdout)
        for name in synthetic.SCENARIOS:
            self.assertIn(name, reply.stdout)
        self.assertEqual(json.loads(self.launch("--json").stdout), synthetic.assess_controls(self.cfg))
        self.configure(min_score=1)
        reply = self.launch(expected=1)
        self.assertIn("自检未通过", reply.stderr)
        self.assertNotIn("自检通过", reply.stdout)
        self.assertIn("无动作", reply.stdout)
        self.assertIn("previous → next", reply.stdout)
        self.assertEqual(json.loads(self.launch("--json", expected=1).stdout),
                         synthetic.assess_controls(self.cfg))

    def test_config_error_is_a_single_machine_readable_failure(self):
        self.configure(window_s=0)
        for missing in (False, True):
            if missing:
                self.path.unlink()
            reply = json.loads(self.launch("--json", expected=1).stdout)
            self.assertIs(reply["passed"], False)
            self.assertIs(reply["synthetic"], True)
            self.assertEqual(reply["scenarios"], {})
            self.assertIn("config.json", reply["error"])


if __name__ == "__main__":
    unittest.main()
