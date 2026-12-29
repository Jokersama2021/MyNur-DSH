# SPDX-License-Identifier: Apache-2.0
"""The lamp example runs with synthetic data only in these tests."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
with patch.object(sys, "path", [str(ROOT / "examples"), str(ROOT), *sys.path]):
    import mynur_signal
    import signal_control as control
    import signals


def sequence(*levels):
    return signals.timeline("steady")[:4] + [
        dict(tick=tick, state="ready", valid=5, score=level)
        for tick, level in enumerate(levels, 5)
    ]


class SignalControlTests(unittest.TestCase):
    def observe(self, frames):
        """Read the persistent component after each frame, including missed updates."""
        component = [None]
        observed = []

        def stream():
            for frame in frames:
                yield frame
                observed.append(component[-1])

        control.run_control(stream(), component.append, lambda: component.append(None))
        self.assertIsNone(component[-1], "the output must clear on normal exit")
        return observed

    def test_lamp_uses_two_thresholds_and_resets_on_exit(self):
        states = self.observe(sequence(0.79, 0.80, 0.72, 0.65, 0.79, 0.81))
        self.assertEqual(states, [None] * 5 + [0.80, 0.72, None, None, 0.81])

    def test_bad_frames_clear_output_and_require_a_fresh_window(self):
        for bad in (
            None, {"state": "poor_quality"}, {"state": "dropout"}, {"tick": 5},
            {"score": True}, {"score": float("nan")}, {"score": 1.1}, {"valid": 4},
        ):
            with self.subTest(bad=bad):
                frames = sequence(*([0.9] * 7))
                frames[5] = None if bad is None else {**frames[5], **bad}
                self.assertEqual(self.observe(frames)[4:], [0.9] + [None] * 5 + [0.9])

    def test_missing_tick_cannot_leave_the_lamp_lit(self):
        frames = sequence(*([0.9] * 7))
        del frames[5]
        self.assertEqual(self.observe(frames)[4:], [0.9] + [None] * 4 + [0.9])

    def test_output_callback_failure_still_resets(self):
        events = []

        def adjust(level):
            events.append(level)
            raise RuntimeError("component unavailable")

        with self.assertRaisesRegex(RuntimeError, "component unavailable"):
            control.run_control(sequence(0.9), adjust, lambda: events.append(None))
        self.assertEqual(events[-2:], [0.9, None])

    def test_synthetic_cli_works_without_site_packages_or_a_device(self):
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-S", "-X", "utf8", control.__file__],
            cwd=ROOT.parent, timeout=10, capture_output=True, encoding="utf-8", check=True,
        )
        lines = result.stdout.splitlines()
        self.assertIn("Synthetic", lines[0])
        self.assertEqual(lines[1:3], ["Lamp OFF", "Lamp ON  82%"])
        self.assertEqual(lines[-1], "Lamp OFF")
        self.assertEqual(result.stderr, "")

    def test_live_cli_closes_on_limit_or_ctrl_c(self):
        for options in (["--ticks", "5"], []):
            closed = []

            def feed():
                try:
                    yield from sequence(0.9)
                    if options:
                        self.fail("frame limit was ignored")
                    raise KeyboardInterrupt
                finally:
                    closed.append(True)

            output = StringIO()
            with self.subTest(options=options), redirect_stdout(output), \
                    patch.object(mynur_signal, "frames", return_value=feed()) as connect:
                control.main(["--source-id", "示例 A", "--channel", "Fp1", *options])
                connect.assert_called_once_with("示例 A", "Fp1")
                self.assertEqual(output.getvalue().splitlines(), [
                    "Lamp OFF", "Lamp ON  90%", "Lamp OFF",
                ])
                self.assertEqual(closed, [True])

    def test_incomplete_live_options_never_open_a_stream(self):
        with patch.object(mynur_signal, "frames") as connect:
            for args in (["--source-id", "test"], ["--channel", "Fp1"],
                         ["--source-id", "test", "--channel", " "], ["--ticks", "0"]):
                with self.subTest(args=args), redirect_stderr(StringIO()), \
                        self.assertRaises(SystemExit) as error:
                    control.main(args)
                self.assertEqual(error.exception.code, 2)
            connect.assert_not_called()


if __name__ == "__main__":
    unittest.main()
