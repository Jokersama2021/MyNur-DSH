# SPDX-License-Identifier: Apache-2.0
"""Exercise the generated experiment CLI offline, with a synthetic inlet."""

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


ROOT = Path(__file__).resolve().parents[1]
SOURCE = "fake-id-must-stay-local"
COLLECT = ("collect", "--plan", "plan.json", "--out", "trials.json", "--source-id")
VALIDATE = ("validate", "--data", "trials.json", "--out", "validation.json")
FIT = ("fit", "--data", "trials.json", "--report", "validation.json", "--out", "model.json")
PREDICT = ("predict", "--model", "model.json", "--scores")


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.project = self.work / "实验 project"
        (self.project / "ssvep").mkdir(parents=True)
        shutil.copyfile(ROOT / "starter" / "experiment.py", self.project / "experiment.py")
        for path in (ROOT / "ssvep").glob("*.py"):
            shutil.copyfile(path, self.project / "ssvep" / path.name)
        for name in ("controls.py", "main.py", "mynur_signal.py", "ssvep/live.py"):
            (self.project / name).write_text('raise AssertionError("Unexpected import")', encoding="utf-8")
        self.write_config()

    def write_config(self, **options):
        text = json.dumps(normalize(options), ensure_ascii=False)
        (self.project / "config.json").write_text(text, encoding="utf-8")

    def read(self, name):
        text = (self.work / name).read_text(encoding="utf-8")
        self.assertNotIn(SOURCE, text)
        self.assertNotIn(str(self.work), text)
        return json.loads(text)

    def cli(self, *args, answers="", expected=0):
        result = subprocess.run(
            [sys.executable, "-I", "-S", str(self.project / "experiment.py"), *args],
            input=answers, cwd=self.work, text=True, encoding="utf-8", capture_output=True, timeout=20,
        )
        output = result.stdout + result.stderr
        self.assertEqual(result.returncode, expected, output)
        self.assertNotIn("Traceback", output)
        self.assertNotIn(SOURCE, output)
        self.assertNotIn(str(self.work), output)
        return output

    def simulate(self, *options):
        self.cli("plan", "--out", "plan.json", *options)
        text = self.cli("simulate", "--plan", "plan.json", "--out", "trials.json")
        self.assertIn("合成数据", text)
        return self.read("trials.json")

    def test_default_rehearsal_validation_and_offline_prediction(self):
        data = self.simulate()
        self.assertEqual(data["origin"], "synthetic")
        self.assertEqual(data["plan"], self.read("plan.json"))
        self.assertEqual(len(data["trials"]), 12)
        for trial in data["trials"]:
            self.assertEqual(set(trial), {"run", "trial", "target", "scores"})
        self.assertIn("通过", self.cli(*VALIDATE))
        self.assertIs(self.read("validation.json")["passed"], True)
        self.assertIn("离线模型", self.cli(*FIT))
        self.assertEqual(self.read("model.json")["origin"], "synthetic")
        text = self.cli(*PREDICT, ".1", ".2", ".8", ".03")
        for term in ("合成数据", "up", "12 Hz", "未触发动作"):
            self.assertIn(term, text)
        self.assertIn("不确定", self.cli(*PREDICT, ".8", ".8", ".1", ".1"))
        self.cli(*PREDICT, "NaN", ".1", ".1", ".1", expected=2)
        self.write_config(min_margin=0.3)
        self.cli(*PREDICT, ".1", ".2", ".8", ".03", expected=1)
        self.assertFalse((self.project / "model.json").exists())

    def test_unmarked_trials_never_get_supervised_labels(self):
        data = self.simulate("--unmarked", "--runs", "3", "--repeats", "2", "--seed", "71")
        self.assertEqual(len(data["trials"]), 24)
        self.assertTrue(all(t["target"] is None for t in data["trials"]))
        self.cli(*VALIDATE, expected=1)
        self.assertFalse((self.work / "validation.json").exists())
        self.write_config(confirm_windows=3)
        self.cli("simulate", "--plan", "plan.json", "--out", "new.json", expected=1)
        self.assertFalse((self.work / "new.json").exists())

    def test_failed_report_is_saved_and_cannot_be_forced_to_pass(self):
        self.write_config(min_score=1)
        self.simulate()
        self.assertIn("未通过", self.cli(*VALIDATE, expected=1))
        report = self.read("validation.json")
        self.assertIs(report["passed"], False)
        self.cli(*FIT, expected=1)
        report["passed"] = True
        (self.work / "validation.json").write_text(json.dumps(report), encoding="utf-8")
        self.cli(*FIT, expected=1)
        self.assertFalse((self.work / "model.json").exists())

    def mock_input(self, *, unmarked=False):
        self.write_config(frequencies_hz=[8, 10], channels=["通道一"])
        self.cli("plan", "--out", "plan.json", "--runs", "1", *(["--unmarked"] if unmarked else []))
        # Replace the inlet only. Preflight and each trial must open and
        # close a fresh stream, validate real sample blocks and compute CCA.
        (self.project / "ssvep" / "live.py").write_text(dedent("""
            from .synthetic import steps
            count = 0

            def live_steps(config, source_id, *, trial=False):
                global count
                count += 1
                assert trial is (count > 1)
                print("OPEN")
                try:
                    if source_id.endswith("error"):
                        raise RuntimeError(source_id)
                    if count == 3 and source_id.endswith("gap"):
                        yield None
                    if count == 3 and source_id.endswith("interrupt"):
                        raise KeyboardInterrupt
                    yield from steps(config)
                finally:
                    print("CLOSED")
        """), encoding="utf-8")

    def test_check_and_per_trial_confirmation_use_only_the_explicit_source(self):
        self.mock_input()
        checked = self.cli("check", "--source-id", SOURCE)
        self.assertIn("500 个样本", checked)
        self.assertEqual(checked.count("CLOSED"), 1)
        self.cli("check", "--source-id", SOURCE + "-error", expected=1)
        text = self.cli(*COLLECT, SOURCE, answers="yes\n是\nyes\n")
        self.assertLess(text.index("已连接"), text.index("OPEN"))
        self.assertEqual(text.count("OPEN"), 3)
        self.assertEqual(text.count("CLOSED"), 3)
        self.assertIn("本地采集", text)
        data = self.read("trials.json")
        self.assertEqual(data["origin"], "local")
        self.assertEqual(len(data["trials"]), 2)
        for trial in data["trials"]:
            self.assertEqual(set(trial), {"run", "trial", "target", "scores"})
            self.assertEqual(len(trial["scores"]), 2)

    def test_unmarked_collection_preserves_absent_targets(self):
        self.mock_input(unmarked=True)
        text = self.cli(*COLLECT, SOURCE, answers="yes\nyes\nyes\n")
        self.assertIn("无标记", text)
        self.assertTrue(all(t["target"] is None for t in self.read("trials.json")["trials"]))

    def test_one_config_bom_and_legacy_pipe_can_confirm_in_chinese(self):
        self.mock_input()
        cfg = self.project / "config.json"
        cfg.write_text(cfg.read_text(encoding="utf-8"), encoding="utf-8-sig")
        for codepage in ("cp936", "utf-8"):
            args = ["collect", "--source-id", SOURCE, "--plan", "plan.json", "--out", codepage + ".json"]
            result = subprocess.run(
                [sys.executable, "-S", str(self.project / "experiment.py"), *args], cwd=self.work,
                env={**os.environ, "PYTHONIOENCODING": "cp936"}, timeout=20, capture_output=True,
                input="是\nyes\n是\n".encode(codepage),
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("本地采集", result.stdout.decode("utf-8"))
            self.assertEqual(self.read(codepage + ".json")["origin"], "local")

    def test_cancellation_gap_and_interrupt_discard_partial_results(self):
        self.mock_input()
        for suffix, answers, opened, code in (
            ("", "", 0, 1), ("", "no\n", 0, 1), ("", "yes\n", 1, 1),
            ("", "yes\nyes\nno\n", 2, 1), ("-error", "yes\n", 1, 1),
            ("-gap", "yes\nyes\nyes\n", 3, 1), ("-interrupt", "yes\nyes\nyes\n", 3, 130),
        ):
            with self.subTest(suffix=suffix, answers=answers):
                text = self.cli(*COLLECT, SOURCE + suffix, answers=answers, expected=code)
                self.assertEqual(text.count("OPEN"), opened)
                self.assertEqual(text.count("CLOSED"), opened)
                self.assertFalse((self.work / "trials.json").exists())

    def test_existing_output_and_invalid_inputs_fail_before_acquisition(self):
        self.mock_input()
        target = self.work / "trials.json"
        target.write_bytes(b"original")
        text = self.cli(*COLLECT, SOURCE, answers="yes\nyes\nyes\n", expected=1)
        self.assertNotIn("OPEN", text)
        self.assertEqual(target.read_bytes(), b"original")
        target.unlink()
        plan = self.work / "plan.json"
        text = plan.read_text(encoding="utf-8")
        for extra in ('"schema":1,', '"schema":NaN,', '"schema":1e999,'):
            plan.write_text("{" + extra + text[1:], encoding="utf-8")
            output = self.cli(*COLLECT, SOURCE, answers="yes\nyes\nyes\n", expected=1)
            self.assertNotIn("OPEN", output)
            self.assertFalse(target.exists())
        self.cli("check", "--unexpected", SOURCE, expected=2)
