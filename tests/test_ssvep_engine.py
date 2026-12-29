# SPDX-License-Identifier: Apache-2.0
"""Synthetic tests for frequency-ordered, time-major SSVEP scoring."""

import copy
from math import cos, inf, nan, sin, sqrt, tau
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ssvep.engine import scores, validate_rows
from ssvep.settings import normalize


def cosine(frequency, i):
    # Even around the window center. Integer-cycle tones are mutually
    # orthogonal and have zero slope, giving analytic CCA test cases.
    return cos(tau * frequency * (i - 249.5) / 250)


class CanonicalCorrelations(unittest.TestCase):
    def assert_scores(self, actual, expected):
        self.assertIsInstance(actual, list)
        self.assertEqual(len(actual), len(expected))
        for score, target in zip(actual, expected):
            self.assertIs(type(score), float)
            self.assertTrue(0 <= score <= 1)
            self.assertAlmostEqual(score, target, delta=1e-11)

    def test_single_channel_exact_mixture_order_and_no_decision_gate(self):
        cfg = normalize(dict(channels=["C"], frequencies_hz=[12, 8, 10],
                             min_score=1, min_margin=1))
        rows = tuple((3 * cosine(8, i) + 4 * cosine(10, i),) for i in range(500))
        self.assert_scores(scores(rows, cfg), [0, 0.6, 0.8])

    def test_spatial_combination_recovers_tone_lost_in_each_channel(self):
        cfg = normalize({})
        single = normalize(dict(channels=["C"]))
        rows = []
        for i in range(500):
            target = cosine(10, i)
            interference = 10 * cosine(31, i)
            rows.append([interference + target, interference - target])
        for channel in zip(*rows):
            self.assert_scores(scores([[v] for v in channel], single),
                               [0, 1 / sqrt(101), 0, 0])
        self.assert_scores(scores(rows, cfg), [0, 1, 0, 0])

    def test_harmonic_selection_and_reference_cache_changes(self):
        cfg = normalize(dict(channels=["C"], frequencies_hz=[7, 9], harmonics=3))
        rows = [[cosine(27, i)] for i in range(500)]
        self.assert_scores(scores(rows, cfg), [0, 1])
        self.assert_scores(scores(rows, dict(cfg, harmonics=2)), [0, 0])
        cfg["frequencies_hz"].reverse()
        self.assert_scores(scores(rows, cfg), [1, 0])

    def test_successive_windows_use_only_the_current_signal(self):
        cfg = normalize(dict(channels=["C"]))
        rows = [[0] for _ in range(500)]
        for index in [1, 3, 2, 0, 1]:
            frequency = cfg["frequencies_hz"][index]
            for i, row in enumerate(rows):
                row[0] = cosine(frequency, i)
            self.assert_scores(scores(rows, cfg), [float(j == index) for j in range(4)])

    def test_arbitrary_phase_and_linear_trend(self):
        cfg = normalize(dict(channels=["C"], frequencies_hz=[8.6, 11.25]))
        rows = [[120 - 0.35 * i + 2 * sin(tau * 8.6 * i / 250 + 0.82)
                 - cos(tau * 17.2 * i / 250 - 0.17)] for i in range(500)]
        result = scores(rows, cfg)
        self.assertAlmostEqual(result[0], 1, delta=1e-12)
        self.assertLess(result[1], 0.1)

    def test_duplicate_and_numerically_dependent_channels(self):
        cfg = normalize(dict(channels=["a", "b", "c", "d"]))
        rows = []
        for i in range(500):
            x = 2 * cosine(8, i) + cosine(10, i)
            rows.append([x, x, -3 * x + 0.1 * i, 2 * x + 1e-12 * cosine(12, i)])
        self.assert_scores(scores(rows, cfg), [2 / sqrt(5), 1 / sqrt(5), 0, 0])

    def test_fractional_tones_odd_window_against_independent_reference(self):
        cfg = normalize(dict(sample_rate_hz=125, channels=["a", "b", "c"], window_s=3,
                             step_s=0.2, harmonics=3, frequencies_hz=[7.2, 9.5, 12.6, 15.8]))
        rows = []
        for i in range(375):
            t = i / 125
            rows.append((
                12 + t + 2*sin(tau*7.2*t) + 3*cos(tau*12.6*t + 0.2) + sin(tau*5.7*t),
                6*t + cos(tau*9.5*t - 0.1) + sin(tau*21.6*t) + 2*cos(tau*4.1*t),
                31 - t + sin(tau*15.8*t) - cos(tau*19*t) + sin(tau*5.7*t) + cos(tau*7.2*t),
            ))
        # Independent least-squares detrending and SVD on the full matrices.
        expected = [0.5567342751591049, 0.5244414594476908,
                    0.8065019899589840, 0.5258422071269404]
        self.assert_scores(scores(rows, cfg), expected)
        self.assert_scores(scores([row[::-1] for row in rows], cfg), expected)

    def test_eight_channels_and_six_targets(self):
        cfg = normalize(dict(sample_rate_hz=256, window_s=1, harmonics=3,
                             channels=list("abcdefgh"), adapter="console",
                             frequencies_hz=[5, 7, 9, 11, 13, 17], commands=list("abcdef")))
        rows = [[cos(tau * f * (i - 127.5) / 256) for f in [5, 7, 9, 11, 13, 17, 25, 29]]
                for i in range(256)]
        self.assert_scores(scores(rows, cfg), [1] * 6)


class WindowValidation(unittest.TestCase):
    def setUp(self):
        self.cfg = normalize({})
        self.rows = [[cosine(10, i), cosine(8, i)] for i in range(500)]

    def test_one_step_or_one_window_and_no_mutation(self):
        before = copy.deepcopy((self.rows, self.cfg))
        self.assertIsNone(validate_rows(self.rows[:125], self.cfg))
        first = scores(self.rows, self.cfg)
        self.assertEqual(first, scores(tuple(map(tuple, self.rows)), self.cfg))
        self.assertEqual((self.rows, self.cfg), before)
        with self.assertRaises(ValueError):
            validate_rows(self.rows, self.cfg)
        with self.assertRaises(ValueError):
            validate_rows(self.rows[:124], self.cfg)

    def test_wrong_shape(self):
        for rows in (None, [], self.rows[:-1], self.rows + self.rows[:1],
                     list(zip(*self.rows)), [None] * 500, [[1]] * 500, [[1, 2, 3]] * 500):
            with self.subTest(shape=type(rows)), self.assertRaises(ValueError):
                scores(rows, self.cfg)
        self.rows[-1].pop()
        with self.assertRaises(ValueError):
            scores(self.rows, self.cfg)

    def test_invalid_or_excessive_values_in_one_channel(self):
        for bad in (nan, inf, -inf, None, "25", False, True, 2j, 10**400, 1001, -1001):
            self.rows[10][1] = bad
            for callback, rows in ((validate_rows, self.rows[:125]), (scores, self.rows)):
                with self.subTest(value=bad, check=callback.__name__), self.assertRaises(ValueError):
                    callback(rows, self.cfg)

    def test_flat_stuck_loud_or_only_linear(self):
        for mode, values in (
            ("flat", [2] * 500), ("trend", [0.03*i for i in range(500)]),
            ("near-flat", [1e-12*cosine(8, i) for i in range(500)]),
            ("excessive RMS", [400*cosine(8, i) for i in range(500)]),
            ("frozen across steps", [0 if 114 <= i < 139 else row[1]
                                     for i, row in enumerate(self.rows)]),
        ):
            rows = [[row[0], x] for row, x in zip(self.rows, values)]
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                scores(rows, self.cfg)
        for row in self.rows[:125]:
            row[1] = 0
        with self.assertRaises(ValueError):
            validate_rows(self.rows[:125], self.cfg)


if __name__ == "__main__":
    unittest.main()
