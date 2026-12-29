# SPDX-License-Identifier: Apache-2.0
"""Exercise both the offline model and a synthetic controller at the same boundary."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ssvep.decision import Controller
from ssvep.paradigm import make_plan, synthetic_dataset
from ssvep.settings import normalize
from ssvep.synthetic import steps
from ssvep.training import fit_validated, predict, validate_runs


class Boundaries(unittest.TestCase):
    def test_consistent_margin(self):
        for margin, first, second, expected, shown in [
            (0.10, 0.7, 0.6, True, 0.10),
            (0.10, 0.8, 0.7, True, 0.10),
            (0.10, 0.7, 0.6000000000000001, False, 0.0999999999999999),
            (0.10, 0.7, 0.5999999999999999, True, 0.1000000000000001),
            (0.10, 0.55, 0.45, True, 0.10),
            (0.10, 0.549, 0.4, False, 0.149),
            (1e-15, 0.75, 0.75, False, 0.0),
        ]:
            with self.subTest(margin=margin, first=first, second=second):
                cfg = normalize(dict(frequencies_hz=[10, 12], min_margin=margin, confirm_windows=1))
                data = synthetic_dataset(make_plan(cfg), cfg)
                model = fit_validated(data, cfg, validate_runs(data, cfg))
                actual = predict(model, cfg, [first, second])
                self.assertEqual(actual, 0 if expected else None)

                controller = Controller(cfg)
                stream = steps(cfg)
                with patch("ssvep.engine.scores", return_value=[first, second]):
                    for _ in range(4):
                        response = controller.push(next(stream))
                self.assertEqual(response["command"], "left" if expected else None)
                self.assertEqual(response["state"], "active" if expected else "uncertain")
                self.assertEqual(response["margin"], shown)


if __name__ == "__main__":
    unittest.main()
