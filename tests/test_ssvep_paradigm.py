# SPDX-License-Identifier: Apache-2.0
"""Rehearse trial planning and feature extraction without a stream or model."""

from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
import random
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ssvep import engine
from ssvep.paradigm import make_plan, synthetic_dataset, validate_plan
from ssvep.settings import DEFAULTS, normalize


class PlanTests(unittest.TestCase):
    def test_every_run_is_balanced_and_the_seed_is_local(self):
        before = random.getstate()
        plan = make_plan(DEFAULTS, repeats=3)
        self.assertEqual(set(plan), {"schema", "config", "markers", "runs", "repeats", "seed", "trials"})
        self.assertEqual((plan["schema"], plan["markers"], plan["runs"], plan["seed"]), (1, True, 3, 42))
        self.assertEqual(len(plan["trials"]), 36)
        for run in range(1, 4):
            group = plan["trials"][(run - 1) * 12:run * 12]
            self.assertEqual([(t["run"], t["trial"]) for t in group], [(run, n) for n in range(1, 13)])
            self.assertEqual(Counter(t["target"] for t in group), {i: 3 for i in range(4)})
        self.assertEqual(make_plan(DEFAULTS, repeats=3, seed=42), plan)
        self.assertNotEqual(make_plan(DEFAULTS, repeats=3, seed=43)["trials"], plan["trials"])
        self.assertEqual(validate_plan(json.loads(json.dumps(plan)), DEFAULTS), plan)
        self.assertEqual(before, random.getstate())

    def test_only_complete_configs_and_bounded_exact_plan_parameters(self):
        for cfg in (None, {}, {"sample_rate_hz": 250}, {**DEFAULTS, "harmonics": True}):
            with self.assertRaises(ValueError):
                make_plan(cfg)
        for key, bad_values in {
            "markers": (0, 1, "false", None), "runs": (True, 1., 0, 11),
            "repeats": (False, "2", 0, 6), "seed": (False, 0., -1, 2**31),
        }.items():
            for value in bad_values:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    make_plan(DEFAULTS, **{key: value})
        self.assertEqual(len(make_plan(DEFAULTS, seed=0, runs=1)["trials"]), 4)

    def test_validate_rebuilds_fresh_objects_and_rejects_configuration_drift(self):
        cfg = normalize({})
        plan = make_plan(cfg)
        clean = validate_plan(plan, cfg)
        clean["config"]["commands"].reverse()
        clean["trials"][0]["target"] = None
        self.assertEqual(plan, make_plan(DEFAULTS))
        cfg["channels"].reverse()
        self.assertEqual(plan, make_plan(DEFAULTS))
        for changed in (cfg, normalize({"min_score": .8}), normalize({"window_s": 2.0})):
            with self.assertRaises(ValueError):
                validate_plan(plan, changed)

    def test_type_substitution_reordering_and_unexpected_fields_are_rejected_before_scoring(self):
        original = make_plan(DEFAULTS)
        invalid = [None, [], {**original, "schema": True}, {**original, "schema": 1.0},
                   {**original, "seed": 77}, {**original, "extra": "private-value"},
                   {**original, "trials": original["trials"][:-1]},
                   {**original, "trials": original["trials"][::-1]},
                   {**original, "trials": tuple(original["trials"])},
                   {k: v for k, v in original.items() if k != "repeats"}]
        for key, value in (("run", True), ("trial", 1.0), ("target", True),
                           ("target", 1.0), ("target", None), ("extra", "private-value")):
            plan = deepcopy(original)
            # For strict type checks, change a numeric 1 to its Python-equal
            # boolean or floating-point counterpart.
            trial = next(t for t in plan["trials"] if t.get(key, 1) == 1)
            trial[key] = value
            invalid.append(plan)
        plan = deepcopy(original)
        plan["config"]["frequencies_hz"][0] = 8.0
        invalid.append(plan)
        with patch.object(engine, "scores") as score:
            for i, plan in enumerate(invalid):
                with self.subTest(case=i):
                    with self.assertRaises(ValueError) as error:
                        synthetic_dataset(plan, DEFAULTS)
                    self.assertNotIn("private-value", str(error.exception))
            score.assert_not_called()


class SyntheticTrialsTests(unittest.TestCase):
    def test_each_feature_vector_is_recomputed_from_its_own_full_window(self):
        cfg = normalize({"sample_rate_hz": 100, "window_s": 1.02, "step_s": .29})
        plan = make_plan(cfg)
        with patch.object(engine, "scores", wraps=engine.scores) as score:
            data = synthetic_dataset(plan, cfg)
        self.assertEqual(set(data), {"schema", "origin", "plan", "trials"})
        self.assertEqual((data["schema"], data["origin"], data["plan"]), (1, "synthetic", plan))
        self.assertEqual(score.call_count, 12)
        self.assertEqual(len(data["trials"]), 12)
        starts = set()
        for trial, row, call in zip(plan["trials"], data["trials"], score.call_args_list, strict=True):
            samples, active = call.args
            self.assertEqual(active, cfg)
            self.assertEqual(len(samples), 102)
            self.assertTrue(all(len(sample) == 2 for sample in samples))
            starts.add(tuple(samples[0]))
            values = engine.scores(samples, cfg)
            self.assertEqual(row, dict(trial, scores=values))
            self.assertEqual(values.index(max(values)), trial["target"])
        self.assertEqual(len(starts), 12)
        self.assertEqual(json.loads(json.dumps(data, allow_nan=False)), synthetic_dataset(plan, cfg))
        data["plan"]["trials"].clear()
        self.assertEqual(plan, make_plan(cfg))

    def test_disabling_labels_preserves_the_signal_but_hides_every_target(self):
        marked = synthetic_dataset(make_plan(DEFAULTS), DEFAULTS)
        plan = make_plan(DEFAULTS, markers=False)
        data = synthetic_dataset(plan, DEFAULTS)
        self.assertFalse(data["plan"]["markers"])
        for trial, row, reference in zip(data["plan"]["trials"], data["trials"], marked["trials"], strict=True):
            self.assertIsNone(trial["target"])
            self.assertEqual(row, dict(trial, scores=reference["scores"]))
        plan["trials"][0]["target"] = 0
        with self.assertRaises(ValueError):
            validate_plan(plan, DEFAULTS)

    def test_maximum_trial_count_has_no_recycled_scores(self):
        cfg = normalize(dict(sample_rate_hz=100, channels=["Oz"], window_s=1,
                             frequencies_hz=[7, 9, 11, 13, 15, 17], adapter="console",
                             commands=[f"pick{i}" for i in range(6)]))
        plan = make_plan(cfg, runs=10, repeats=5, seed=2**31 - 1)
        rows = synthetic_dataset(plan, cfg)["trials"]
        self.assertEqual(len(rows), 300)
        self.assertEqual(len({tuple(row["scores"]) for row in rows}), len(rows))


if __name__ == "__main__":
    unittest.main()
