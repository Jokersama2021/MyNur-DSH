# SPDX-License-Identifier: Apache-2.0
"""Offline SSVEP decisions, using real reference scores and controlled edge cases."""

import json
from pathlib import Path
import random
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ssvep import engine
from ssvep.decision import Controller
from ssvep.settings import DEFAULTS, normalize
from ssvep.synthetic import SCENARIOS, run_demo, steps


def actions(frames):
    return [frame["command"] for frame in frames if frame["command"] is not None]


class SyntheticTests(unittest.TestCase):
    def test_sequence_is_deterministic_and_streams_through_the_same_controller(self):
        rng = random.getstate()
        frames = run_demo(DEFAULTS)
        self.assertEqual(random.getstate(), rng)
        controller = Controller(DEFAULTS)
        self.assertEqual(frames, [controller.push(block) for block in steps(DEFAULTS)])
        self.assertEqual(len(frames), 27)
        self.assertEqual(actions(frames), ["left", "right", "up", "down"])
        self.assertEqual(json.loads(json.dumps(frames, allow_nan=False)), frames)
        for frame in frames:
            self.assertEqual(set(frame), {"state", "command", "candidate", "score",
                                         "margin", "scores", "streak"})
            self.assertEqual(frame["command"] is not None, frame["state"] == "active")
        for i, command in enumerate(DEFAULTS["commands"]):
            trial = frames[7 * i:7 * i + 6]
            self.assertEqual([f["state"] for f in trial],
                             ["warming"] * 3 + ["confirming", "active", "held"])
            self.assertEqual([f["candidate"] for f in trial], [None] * 3 + [command] * 3)
            self.assertEqual([f["streak"] for f in trial], [0, 0, 0, 1, 2, 2])

    def test_real_noise_and_competing_tones_never_activate_by_default(self):
        for name in ("idle", "ambiguous"):
            frames = run_demo(DEFAULTS, name)
            self.assertEqual(actions(frames), [])
            self.assertEqual([f["state"] for f in frames], ["warming"] * 3 + ["uncertain"] * 3)
            for frame in frames[3:]:
                self.assertIsNone(frame["candidate"])
                self.assertEqual(frame["streak"], 0)
                if name == "idle":
                    self.assertLess(frame["score"], DEFAULTS["min_score"])
                else:
                    self.assertGreater(min(frame["scores"][:2]), DEFAULTS["min_score"])
                    self.assertLess(frame["margin"], DEFAULTS["min_margin"])

    def test_outage_requires_a_full_window_and_confirmation_again(self):
        frames = run_demo({}, "dropout")
        self.assertEqual(actions(frames), ["left", "right"])
        trial = ["warming"] * 3 + ["confirming", "active", "held"]
        self.assertEqual([f["state"] for f in frames], trial + ["dropout"] * 3 + trial)
        self.assertEqual(SCENARIOS, ("sequence", "idle", "dropout", "ambiguous"))
        with self.assertRaises(ValueError):
            run_demo({}, "unknown")

    def test_six_targets_and_longest_warmup_bound_the_number_of_scored_windows(self):
        cfg = normalize(dict(sample_rate_hz=200, window_s=4, step_s=.1, confirm_windows=5,
                             harmonics=3, frequencies_hz=[8, 9, 10, 11, 12.5, 13],
                             commands=[f"cmd_{i}" for i in range(6)], adapter="console"))
        frames = run_demo(cfg)
        self.assertEqual(len(frames), 275)
        self.assertEqual(sum(bool(f["scores"]) for f in frames), 36)
        self.assertEqual(actions(frames), cfg["commands"])


class ControllerTests(unittest.TestCase):
    def assert_empty(self, frame, state):
        self.assertEqual(frame, dict(state=state, command=None, candidate=None,
                                     score=None, margin=None, scores=[], streak=0))

    def test_one_confirmation_can_fire_at_first_full_step_and_rearm_after_reset(self):
        cfg = normalize(dict(window_s=1, step_s=1, confirm_windows=1))
        block = next(steps(cfg))
        controller = Controller(cfg)
        self.assertEqual(controller.push(block)["command"], "left")
        self.assertEqual(controller.push(block)["state"], "held")
        controller.reset()
        self.assertEqual(controller.push(block)["command"], "left")

    def test_only_consecutive_confident_winners_can_switch_a_held_command(self):
        cfg = normalize(dict(window_s=1, step_s=1, frequencies_hz=[8, 10],
                             min_score=.75, min_margin=.25))
        controller = Controller(cfg)
        block = next(steps(cfg))
        left, right = [.75, .5], [.1, .9]
        # Includes a one-window challenge, a confirmed change and a release.
        series = [[.74, .1], [.9, .9], [.9, .66], left, left, right, left, left,
                  right, right, [.3, .4], right, right] + [right] * 100
        with patch.object(engine, "scores", side_effect=series):
            frames = [controller.push(block) for _ in series]
        self.assertEqual([f["state"] for f in frames[:13]], [
            "uncertain", "uncertain", "uncertain", "confirming", "active",
            "confirming", "confirming", "held", "confirming", "active",
            "uncertain", "confirming", "active",
        ])
        self.assertEqual(actions(frames), ["left", "right", "right"])
        self.assertTrue(all(f["state"] == "held" and f["streak"] == 2 for f in frames[13:]))

    def test_nondivisible_step_takes_latest_window_and_snapshots_mutable_rows(self):
        cfg = normalize(dict(sample_rate_hz=100, step_s=.29, window_s=1.02, channels=["Oz"],
                             commands=["next", "back"], frequencies_hz=[8, 10], adapter="console"))
        controller = Controller(cfg)
        blocks = list(steps(cfg))
        self.assertTrue(all(len(block) == 29 for block in blocks if block is not None))
        self.assertEqual(actions(run_demo(cfg)), ["next", "back"])
        cfg["commands"].reverse()
        with patch.object(engine, "scores", return_value=[.9, .1]) as score:
            for i in range(5):
                block = [[x] for x in range(29 * i, 29 * i + 29)]
                frame = controller.push(block)
                for row in block:
                    row[0] = -1
        self.assertEqual(frame["command"], "next")
        self.assertEqual(score.call_count, 2)
        for call, start in zip(score.call_args_list, (14, 43)):
            self.assertEqual([row[0] for row in call.args[0]], list(range(start, start + 102)))

    def test_missing_or_invalid_step_flushes_previously_confident_data(self):
        clean = list(steps({}))[:6]
        bad = [None, [], clean[0][:-1], clean[0] + [[0, 1]], [[0., 1.]] * 125]
        for row in ([1], [1, 2, 3], [True, 1], ["0", 2], [1, float("nan")],
                    [float("inf"), 2], [1, 10**500]):
            bad.append([row] + clean[0][1:])
        for index, block in enumerate(bad):
            with self.subTest(case=index):
                controller = Controller({})
                self.assertEqual(actions([controller.push(rows) for rows in clean]), ["left"])
                self.assert_empty(controller.push(block), "dropout" if block is None else "invalid")
                for rows in clean[:3]:
                    self.assert_empty(controller.push(rows), "warming")
                self.assertEqual(controller.push(clean[3])["state"], "confirming")
                self.assertEqual(controller.push(clean[4])["command"], "left")

    def test_long_pause_and_explicit_reset_both_forget_the_selection(self):
        controller = Controller({})
        trial = list(steps({}))[:6]
        for _ in range(2):
            self.assertEqual(actions([controller.push(rows) for rows in trial]), ["left"])
            for _ in range(120):
                self.assert_empty(controller.push(None), "dropout")
        for rows in trial[:4]:
            controller.push(rows)
        controller.reset()
        self.assert_empty(controller.push(trial[4]), "warming")

    def test_bad_interval_straddling_two_good_steps_is_rejected_by_full_window(self):
        cfg = normalize({"window_s": 1})
        first, second, third = list(steps(cfg))[:3]
        for row in first[-13:] + second[:13]:
            row[1] = 0.
        for block in (first, second):
            engine.validate_rows(block, cfg)
        controller = Controller(cfg)
        self.assert_empty(controller.push(first), "warming")
        self.assert_empty(controller.push(second), "invalid")
        self.assert_empty(controller.push(third), "warming")

    def test_invalid_scores_do_not_leak_or_leave_a_pending_confirmation(self):
        cfg = normalize(dict(window_s=1, frequencies_hz=[8, 10]))
        block = next(steps(cfg))
        for result in ([], [.9], [True, .2], [1.1, 0], [0, -.1], [float("nan"), .1], ValueError()):
            with self.subTest(result=result), patch.object(engine, "scores", side_effect=[[.9, .1], result]):
                controller = Controller(cfg)
                controller.push(block)
                self.assertEqual(controller.push(block)["state"], "confirming")
                self.assert_empty(controller.push(block), "invalid")
                self.assert_empty(controller.push(block), "warming")


if __name__ == "__main__":
    unittest.main()
