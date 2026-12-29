# SPDX-License-Identifier: Apache-2.0
"""Single-window mapping checks on synthetic trials only."""

import json
import math
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ssvep.collection import scores_from_epochs
from ssvep.paradigm import make_plan, synthetic_dataset
from ssvep.settings import normalize
from ssvep.training import fit_validated, mapping_diagnostic, predict, validate_runs


class MappingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        shutil.copytree(ROOT / "ssvep", self.project / "ssvep", ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copyfile(ROOT / "starter" / "experiment.py", self.project / "experiment.py")
        self.cfg = normalize(dict(frequencies_hz=[10, 12], commands=["previous", "next"],
                                  adapter="console"))

    def cli(self, *args, code=0):
        proc = subprocess.run([sys.executable, "-I", "-B", "experiment.py", *args],
                              cwd=self.project, capture_output=True, encoding="utf-8", timeout=10)
        self.assertEqual(proc.returncode, code, proc.stdout + proc.stderr)
        return proc.stdout + proc.stderr

    def validate(self, data, code=0):
        for name, obj in (("config.json", self.cfg), ("data.json", data)):
            (self.project / name).write_text(json.dumps(obj), encoding="utf-8")
        return self.cli("validate", "--data", "data.json", "--out", "report.json", code=code)

    def test_ordinary_mapping_leaves_report_unchanged(self):
        cfg = self.cfg
        data = synthetic_dataset(make_plan(cfg), cfg)
        self.assertEqual(mapping_diagnostic(data, cfg),
                         dict(matches=6, total=6, abstentions=0, agreement=1.0))
        message = self.validate(data)
        self.assertIn("单窗映射一致率 100.0%", message)
        self.assertIn("离线验证无法证明实时控制有效", message)
        saved = json.loads((self.project / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(saved, validate_runs(data, cfg))
        self.assertNotIn("mapping_diagnostic", saved)
        fit_validated(data, cfg, saved)

    def test_swapped_external_targets_can_pass_offline_validation(self):
        cfg = self.cfg
        plan = make_plan(cfg)
        noise = random.Random(4812)
        epochs = []
        for trial in plan["trials"]:
            freq = cfg["frequencies_hz"][1 - trial["target"]]
            epochs.append([[10 * math.sin(math.tau * freq * i / 250 + phase) + noise.uniform(-0.3, 0.3)
                            for phase in (0, 0.3)] for i in range(500)])
        data = scores_from_epochs(plan, cfg, epochs)
        report = validate_runs(data, cfg)
        self.assertEqual(report["accuracy"], 1)
        self.assertEqual(mapping_diagnostic(data, cfg),
                         dict(matches=0, total=6, abstentions=0, agreement=0.0))
        model = fit_validated(data, cfg, report)
        self.assertEqual(predict(model, cfg, [0.01, 0.99]), 0)
        message = self.validate(data)
        self.assertIn("离线分类准确率 100.0%", message)
        self.assertIn("单窗映射一致率 0.0%", message)
        self.assertIn("请核对频率", message)
        self.cli("fit", "--data", "data.json", "--report", "report.json", "--out", "model.json")
        reply = self.cli("predict", "--model", "model.json", "--scores", "0.01", "0.99")
        self.assertIn("previous", reply)
        self.assertIn("单窗 CCA 最高分目标为 next", reply)

    def test_unmarked_trials_have_no_mapping_result(self):
        cfg = self.cfg
        data = synthetic_dataset(make_plan(cfg, markers=False), cfg)
        with self.assertRaises(ValueError):
            mapping_diagnostic(data, cfg)
        self.assertNotIn("单窗映射一致率", self.validate(data, code=1))
        self.assertFalse((self.project / "report.json").exists())

    def test_rejections_count_as_misses(self):
        self.cfg["min_score"] = 1
        cfg = self.cfg
        data = synthetic_dataset(make_plan(cfg), cfg)
        self.assertEqual(mapping_diagnostic(data, cfg),
                         dict(matches=0, total=6, abstentions=6, agreement=0.0))
        self.assertIn("拒判 6 次", self.validate(data, code=1))
        report = json.loads((self.project / "report.json").read_text(encoding="utf-8"))
        self.assertIs(report["passed"], False)
        with self.assertRaises(ValueError):
            fit_validated(data, cfg, report)


if __name__ == "__main__":
    unittest.main()
