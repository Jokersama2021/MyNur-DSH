# SPDX-License-Identifier: Apache-2.0
"""Offline checks for the standalone text meter. No LSL streams are opened."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples"))
import level_meter as meter

LIVE = ["--source-id", "示例 01", "--channel", "CH1"]


class LevelMeterTests(unittest.TestCase):
    def test_offline_from_absolute_unicode_path_without_site_packages(self):
        with tempfile.TemporaryDirectory(prefix="电平仪 空格 ") as temp:
            package = Path(temp).resolve() / "插件"
            script = package / "examples" / "level_meter.py"
            script.parent.mkdir(parents=True)
            for path in (script, package / "signals.py", package / "mynur_signal.py"):
                shutil.copyfile(ROOT / path.relative_to(package), path)
            result = subprocess.run(
                [sys.executable, "-I", "-B", "-S", "-X", "utf8", str(script)],
                cwd=temp, capture_output=True, timeout=10, encoding="utf-8",
            )
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        title, *lines = result.stdout.splitlines()
        self.assertIn("Synthetic playback (mixed)", title)
        self.assertEqual(len(lines), 36)
        self.assertIn("control=82%", lines[4])
        self.assertEqual(lines[7].split()[1:3], ["poor_quality", "0/5"])
        self.assertEqual(lines[14].split()[1:3], ["dropout", "0/5"])
        self.assertEqual([i for i, line in enumerate(lines, 1) if "control=" in line],
                         [5, 6, 7, 14, *range(21, 37)])
        for line in lines:
            if "control=" not in line:
                self.assertNotIn("#", line)

    def test_callback_receives_only_full_windows_and_normalized_levels(self):
        calls = []
        with redirect_stdout(StringIO()):
            meter.run(meter.timeline("mixed"), lambda tick, level: calls.append((tick, level)))
        self.assertEqual([tick for tick, _ in calls], [5, 6, 7, 14, *range(21, 37)])
        self.assertAlmostEqual(calls[0][1], 0.822)
        self.assertTrue(all(0 <= value <= 1 for _, value in calls))

    def test_gap_stale_score_or_short_window_cannot_trigger_a_control(self):
        for bad in (None, {"state": "dropout"}, {"state": "poor_quality"}, {"valid": 4},
                    {"score": float("nan")}, {"score": True}, {"score": 1.1}):
            with self.subTest(bad=bad), redirect_stdout(StringIO()):
                frames = meter.timeline("steady")[:11]
                if bad is None:
                    del frames[5]  # Missing tick, even though subsequent frames claim readiness.
                else:
                    frames[5].update(bad)
                ticks = []
                meter.run(frames, lambda tick, _: ticks.append(tick))
                self.assertEqual(ticks, [5, 11])

    def test_unpaired_or_blank_options_never_start_live_input(self):
        with patch.object(meter.mynur_signal, "frames") as live:
            for args in (LIVE[:2], LIVE[2:], [*LIVE[:3], " "], ["--source-id", "", *LIVE[2:]]):
                errors = StringIO()
                with self.subTest(args=args), redirect_stderr(errors), self.assertRaises(SystemExit) as error:
                    meter.main(args)
                self.assertEqual(error.exception.code, 2)
                self.assertIn("together", errors.getvalue())
            live.assert_not_called()

    def test_explicit_live_source_passes_exact_labels_and_handles_interrupt(self):
        closed = []

        def fake_stream():
            try:
                yield from meter.timeline("steady")[:5]
                raise KeyboardInterrupt
            finally:
                closed.append(True)

        output = StringIO()
        with patch.object(meter.mynur_signal, "frames", return_value=fake_stream()) as live:
            with redirect_stdout(output):
                meter.main(LIVE)
            live.assert_called_once_with("示例 01", "CH1")
        self.assertEqual(closed, [True])
        self.assertEqual(output.getvalue().count("control="), 1)
        self.assertNotIn("Synthetic", output.getvalue())

    def test_optional_dependency_is_required_only_for_live_input(self):
        output, errors = StringIO(), StringIO()
        with patch.dict(sys.modules, {"pylsl": None}), redirect_stdout(output), redirect_stderr(errors):
            meter.main([])
            self.assertIn("Synthetic playback", output.getvalue())
            with self.assertRaises(SystemExit) as exit_code:
                meter.main(LIVE)
        self.assertEqual(exit_code.exception.code, 2)
        self.assertIn("pylsl", errors.getvalue())
        self.assertNotIn("Traceback", errors.getvalue())

    def test_live_failure_exits_clearly_without_falling_back_to_synthetic(self):
        for error in (RuntimeError("Missing pylsl"), ValueError("Unknown source"), OSError("Lost inlet")):
            output, errors = StringIO(), StringIO()
            with self.subTest(error=error), patch.object(meter.mynur_signal, "frames", side_effect=error):
                with redirect_stdout(output), redirect_stderr(errors), self.assertRaises(SystemExit) as exit_code:
                    meter.main(LIVE)
                self.assertEqual(exit_code.exception.code, 2)
                self.assertEqual(output.getvalue(), "")
                self.assertIn(str(error), errors.getvalue())
                self.assertNotIn("Traceback", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
