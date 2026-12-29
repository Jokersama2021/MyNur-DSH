# SPDX-License-Identifier: Apache-2.0
"""Offline validation, fitting and saved-model integrity checks."""

from copy import deepcopy
import hashlib
import json
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ssvep.paradigm import make_plan, synthetic_dataset
from ssvep.settings import normalize
from ssvep.training import fit_validated, predict, validate_runs


def fixture(cfg, vector, runs=3):
    """Algebraic fixtures make the expected confusion counts explicit."""
    plan = make_plan(cfg, runs=runs)
    trials = [dict(t, scores=vector(t["run"], t["target"])) for t in plan["trials"]]
    return dict(schema=1, origin="synthetic", plan=plan, trials=trials)


def confidence_fixture(cfg, rejected):
    def vector(run, label):
        values = [0.05] * len(rejected)
        values[label] = (0.4 if run <= rejected[label] else 0.8) + run / 1000
        return values
    return fixture(cfg, vector, runs=10)


def roundtrip(data):
    return json.loads(json.dumps(data, allow_nan=False))


class RunValidation(unittest.TestCase):
    def test_independent_synthetic_trials_end_to_end(self):
        cfg = normalize({})
        data = synthetic_dataset(make_plan(cfg), cfg)
        original = deepcopy(data)
        with patch("ssvep.training.fit_validated", side_effect=AssertionError):
            report = validate_runs(data, cfg)
        self.assertIs(report["passed"], True)
        self.assertEqual(report["origin"], "synthetic")
        self.assertEqual(report["recall"], [1.0] * 4)
        self.assertEqual(report["correct"], report["total"])
        self.assertEqual(report["abstentions"], 0)
        self.assertEqual(report["accuracy"], 1.0)
        self.assertEqual(len(report["folds"]), 3)
        for run, fold in enumerate(report["folds"], 1):
            self.assertEqual(fold["held_out_run"], run)
            self.assertEqual(fold["train_count"], 8)
            self.assertEqual(fold["test_count"], 4)
        model = fit_validated(roundtrip(data), cfg, roundtrip(report))
        self.assertEqual(model["dataset_sha256"], report["dataset_sha256"])
        self.assertEqual(model["origin"], "synthetic")
        self.assertNotIn("trials", model)
        self.assertNotIn("trials", report)
        self.assertEqual(predict(roundtrip(model), cfg, [0.1, 0.2, 0.8, 0.03]), 2)
        self.assertEqual(original, data)
        cfg["channels"].reverse()
        self.assertNotEqual(cfg, model["config"])

    def test_noisy_synthetic_trials_fail_an_unattainable_gate(self):
        cfg = normalize(dict(min_score=1))
        data = synthetic_dataset(make_plan(cfg), cfg)
        report = validate_runs(data, cfg)
        self.assertIs(report["passed"], False)
        self.assertEqual(report["accuracy"], 0)
        self.assertEqual(report["abstentions"], 12)
        with self.assertRaises(ValueError):
            fit_validated(data, cfg, roundtrip(report))

    def test_held_out_run_cannot_influence_its_own_centroids(self):
        cfg = normalize(dict(frequencies_hz=[8, 10]))
        # The first run's class 0 point is nearer to class 1 if its entire
        # run is held out. Fitting on all runs puts the same point in class 0.
        by_class = [
            [[0.60, 0.35], [0.95, 0.05], [0.97, 0.03]],
            [[0.33, 0.59], [0.34, 0.60], [0.35, 0.61]],
        ]
        data = fixture(cfg, lambda run, target: by_class[target][run - 1])
        report = validate_runs(data, cfg)
        self.assertEqual(report["folds"][0]["confusion"], [[0, 1], [0, 1]])
        self.assertEqual(report["confusion"], [[2, 1], [0, 3]])
        self.assertEqual(report["accuracy"], 5 / 6)
        self.assertEqual(report["recall"], [2 / 3, 1.0])
        model = fit_validated(data, cfg, report)
        self.assertEqual(predict(model, cfg, by_class[0][0]), 0)
        self.assertAlmostEqual(model["centroids"][0][0], 0.84)

    def test_inclusive_accuracy_and_recall_count_abstentions(self):
        cfg = normalize(dict(frequencies_hz=[8, 10]))
        data = confidence_fixture(cfg, [5, 1])
        report = validate_runs(data, cfg)
        self.assertEqual(report["confusion"], [[5, 0], [0, 9]])
        self.assertEqual(report["abstentions_by_class"], [5, 1])
        self.assertEqual(report["abstentions"], 6)
        self.assertEqual(report["recall"], [0.5, 0.9])
        self.assertEqual(report["accuracy"], 0.7)
        self.assertIs(report["passed"], True)
        fit_validated(data, cfg, report)

    def test_low_accuracy_or_one_weak_class_blocks_training(self):
        for counts, expected in (([4, 3], 0.65), ([10, 0, 0, 0], 0.75), ([10, 10], 0)):
            cfg = normalize(dict(frequencies_hz=[8, 10, 12, 15][:len(counts)]))
            data = confidence_fixture(cfg, counts)
            report = validate_runs(data, cfg)
            self.assertEqual(report["accuracy"], expected)
            self.assertIs(report["passed"], False)
            with self.assertRaises(ValueError):
                fit_validated(data, cfg, report)
            report["passed"] = True
            with self.assertRaises(ValueError):
                fit_validated(data, cfg, report)

    def test_no_markers_or_too_few_runs(self):
        cfg = normalize({})
        for plan in (make_plan(cfg, markers=False), make_plan(cfg, runs=2, repeats=3)):
            data = synthetic_dataset(plan, cfg)
            with self.assertRaises(ValueError):
                validate_runs(data, cfg)
            with self.assertRaises(ValueError):
                fit_validated(data, cfg, {"passed": True})

    def test_maximum_plan_holds_out_all_repetitions_together(self):
        cfg = normalize(dict(frequencies_hz=[5, 7, 9, 11, 13, 17],
                             commands=list("abcdef"), adapter="console"))
        plan = make_plan(cfg, runs=10, repeats=5)
        trials = []
        for trial in plan["trials"]:
            vector = [0] * 6
            vector[trial["target"]] = 0.8 + trial["run"]/100 + trial["trial"]/10000
            trials.append(dict(trial, scores=vector))
        data = dict(schema=1, origin="synthetic", plan=plan, trials=trials)
        report = validate_runs(data, cfg)
        self.assertIs(report["passed"], True)
        self.assertEqual(report["total"], 300)
        self.assertEqual(len(report["folds"]), 10)
        for fold in report["folds"]:
            self.assertEqual(fold["train_count"], 270)
            self.assertEqual(fold["test_count"], 30)


class IntegrityChecks(unittest.TestCase):
    def setUp(self):
        self.cfg = normalize(dict(channels=["测试甲", "测试乙"], frequencies_hz=[8, 10]))
        self.data = confidence_fixture(self.cfg, [0, 0])
        self.report = validate_runs(self.data, self.cfg)
        self.model = fit_validated(self.data, self.cfg, self.report)

    def test_canonical_digest_and_origin_binding(self):
        packed = json.dumps(self.data, ensure_ascii=False, sort_keys=True,
                            allow_nan=False, separators=(",", ":"))
        self.assertEqual(self.report["dataset_sha256"], hashlib.sha256(packed.encode()).hexdigest())
        self.assertEqual(self.report, validate_runs(json.loads(packed), self.cfg))
        # Exercise the local schema with a mock. No hardware or user data.
        local = dict(self.data, origin="local")
        report = validate_runs(local, self.cfg)
        self.assertNotEqual(report["dataset_sha256"], self.report["dataset_sha256"])
        self.assertEqual(fit_validated(local, self.cfg, report)["origin"], "local")
        with self.assertRaises(ValueError):
            fit_validated(local, self.cfg, self.report)

    def test_changed_data_even_with_identical_metrics(self):
        self.data["trials"][0]["scores"][0] += 0.0025
        updated = validate_runs(self.data, self.cfg)
        self.assertEqual(self.report["accuracy"], updated["accuracy"])
        self.assertNotEqual(self.report["dataset_sha256"], updated["dataset_sha256"])
        with self.assertRaises(ValueError):
            fit_validated(self.data, self.cfg, self.report)

    def test_reject_duplicate_vectors_and_invalid_structure(self):
        first = self.data["trials"][0]
        trials = self.data["trials"]
        broken = [
            None, {}, dict(self.data, schema=True), dict(self.data, schema=1.0),
            dict(self.data, origin="mixed"), dict(self.data, extra=0),
            dict(self.data, plan=dict(self.data["plan"], runs=3)),
            dict(self.data, trials=trials[::-1]), dict(self.data, trials=trials[:-1]),
            dict(self.data, trials=trials + [first]), dict(self.data, trials=tuple(trials)),
            dict(self.data, trials=[dict(first, scores=trials[2]["scores"]), *trials[1:]]),
        ]
        for change in ({"origin": "local"}, {"samples": []}, {"target": None},
                       {"target": bool(first["target"])}, {"run": 1.0}, {"trial": True},
                       {"scores": [1]}, {"scores": (1, 0)}, {"target": 1 - first["target"]}):
            broken.append(dict(self.data, trials=[dict(first, **change), *trials[1:]]))
        for i, data in enumerate(broken):
            with self.subTest(i=i), self.assertRaises(ValueError):
                validate_runs(data, self.cfg)
            with self.subTest(i=i), self.assertRaises(ValueError):
                fit_validated(data, self.cfg, self.report)

    def test_bad_scores_rejected_in_training_and_prediction(self):
        for bad in (math.inf, -math.inf, math.nan, -0.01, 1.01, 10**400,
                    "0.8", True, False, None, [], {}):
            data = deepcopy(self.data)
            data["trials"][0]["scores"][0] = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_runs(data, self.cfg)
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                predict(self.model, self.cfg, [0.8, bad])
        for scores in (None, [0.9], [0.9, 0.4, 0.1]):
            with self.assertRaises(ValueError):
                predict(self.model, self.cfg, scores)

    def test_nonidentical_report_invalidates_fit(self):
        altered = deepcopy(self.report)
        altered["folds"][0]["confusion"][0][0] = 2
        for report in (None, altered, dict(self.report, passed=1), dict(self.report, correct=20.0),
                       dict(self.report, folds=tuple(self.report["folds"])),
                       dict(self.report, extra=True), dict(self.report, method="other"),
                       dict(self.report, dataset_sha256="0"*64), dict(self.report, accuracy=0.9)):
            with self.assertRaises(ValueError):
                fit_validated(self.data, self.cfg, report)

    def test_parameter_changes_require_revalidation(self):
        for cfg in ({}, dict(self.cfg, step_s=1), dict(self.cfg, min_score=0.65),
                    dict(self.cfg, channels=self.cfg["channels"][::-1]),
                    dict(self.cfg, frequencies_hz=[8.0, 10])):
            with self.assertRaises(ValueError):
                validate_runs(self.data, cfg)
            with self.assertRaises(ValueError):
                fit_validated(self.data, cfg, self.report)
            with self.assertRaises(ValueError):
                predict(self.model, cfg, [0.8, 0.2])

    def test_invalid_or_altered_models_never_predict(self):
        model = self.model
        for damaged in (None, {}, dict(model, schema=True), dict(model, method="other"),
                        dict(model, config={}), dict(model, origin="local"), dict(model, extra=True),
                        dict(model, centroids=[[0, 1]]), dict(model, centroids=[[0, 1], [1, 0]]),
                        dict(model, centroids=[[math.nan, 1], [1, 0]]),
                        dict(model, model_sha256="0"*64), dict(model, dataset_sha256="0"*64)):
            with self.assertRaises(ValueError):
                predict(damaged, self.cfg, [0.8, 0.2])


class OfflinePrediction(unittest.TestCase):
    def test_uses_centroid_with_score_margin_and_tie_guards(self):
        cfg = normalize(dict(frequencies_hz=[8, 10], min_score=0.625, min_margin=0.25))
        # Both classes have the same strongest coordinate. Nearest centroids
        # still separate their distinct amplitude patterns.
        data = fixture(cfg, lambda run, label: [0.9 if label else 0.7, 0.03 + 0.01*run])
        model = fit_validated(data, cfg, validate_runs(data, cfg))
        self.assertEqual(predict(model, cfg, [0.9, 0.05]), 1)
        self.assertEqual(predict(model, cfg, [0.7, 0.05]), 0)
        self.assertIsNone(predict(model, cfg, [0.8, 0.05]))
        self.assertIsNone(predict(model, cfg, [0.624, 0.05]))
        self.assertIsNone(predict(model, cfg, [0.625, 0.376]))
        self.assertEqual(predict(model, cfg, [0.625, 0.375]), 0)


if __name__ == "__main__":
    unittest.main()
