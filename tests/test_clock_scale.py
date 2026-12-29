# SPDX-License-Identifier: Apache-2.0
"""Clock boundaries using synthetic seconds, offsets, packets and outlets only."""

import math
from pathlib import Path
import sys
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mynur_signal as signal


EPOCH = 1_800_000_000
RATE = 250
# local, correction, remote stamp, direction making the age invalid
LIMITS = ((10000.022, 0.005, 9999.817, -1), (10000.005, 0.003, 10000.022, 1))


def read(local, offset, stamps, *, wall=False, start=None):
    clock = SimpleNamespace(local_clock=lambda: local, time_correction=lambda timeout: offset)
    return signal._clock_now(clock, clock, stamps, wall, not_before=start)


def stamps(tail):
    return [tail - i / RATE for i in reversed(range(RATE))]


@patch.object(signal, "time", return_value=EPOCH)
class ClockScaleTests(unittest.TestCase):
    def test_inclusive_age_without_blanket_tolerance(self, _wall):
        for local, offset, tail, outward in LIMITS:
            # The nearest representable step farther out is already too old or too new.
            for shift in (-1e-6, 0, math.ulp(tail), 1e-11, 1e-9, 1e-6):
                with self.subTest(local=local, shift=shift):
                    stamp = tail + outward * shift
                    now, pinned = read(local, offset, [stamp])
                    self.assertIs(pinned, False if shift <= 0 else None)
                    self.assertEqual(now is not None, shift <= 0)

    def test_independent_millisecond_readings_across_clock_scales(self, _wall):
        # Build the three readings independently from exact integer milliseconds.
        for base in (0, 10_000, 16_384, 1_000_000, EPOCH):
            for correction in (-17009, 5, 77123375, EPOCH * 1000 + 3):
                for age, direction in ((200, -1), (-20, 1)):
                    local = (base * 1000 + correction + age - 3) / 1000
                    tail = (base * 1000 - 3) / 1000
                    with self.subTest(base=base, correction=correction, age=age):
                        self.assertIs(read(local, correction / 1000, [tail])[1], False)
                        self.assertEqual(read(local, correction / 1000, [tail + direction * 1e-6]),
                                         (None, None))
        # An unresolvable corrected clock must not be selected by cancellation.
        self.assertEqual(read(2.0**60, 2.0**60, [0], wall=None), (None, None))
        self.assertIs(read(2.0**60, 2.0**60, [EPOCH], wall=None)[1], True)

    def test_cadence_between_two_differently_corrected_readings(self, _wall):
        for previous, offset, local, correction, tail, direction in (
            (10000.004, .001, 10000.987, .004, 9999.973, -1),  # 0.98 s
            (10000.005, .001, 10001.209, .005, 10000.014, 1),  # 1.20 s
        ):
            for shift in (-1e-6, 0, math.ulp(local), 1e-11, 1e-9, 1e-6):
                with self.subTest(local=local, shift=shift):
                    converter = signal.SignalConverter(RATE)
                    first = read(previous, offset, [tail])[0]
                    second = read(local + direction * shift, correction, [tail + 1])[0]
                    self.assertIsNotNone(second)  # The age itself is inside the bounds.
                    values = [-25, 25] * (RATE // 2)
                    self.assertEqual(converter.update(values, stamps(tail), now=first)["valid"], 1)
                    frame = converter.update(values, stamps(tail + 1), now=second)
                    self.assertEqual(frame["valid"], 2 if shift <= 0 else 0)

    def test_large_readings_cannot_hide_a_microsecond_of_excess_cadence(self, _wall):
        # The four clocks here have a joint rounding span above one microsecond.
        for local, correction, exact, outside, next_correction in (
            (3599999999.445, 1799999999.991, 3600000000.659, 3600000000.659001, 1800000000.005),
            (3600000000.74, 1800000000.005, 3600000001.728, 3600000001.727999, 1800000000.013),
        ):
            previous = signal._CorrectedTime(local, correction)
            for reading in (exact, outside):
                with self.subTest(local=local, reading=reading):
                    now = signal._CorrectedTime(reading, next_correction)
                    self.assertEqual(signal._within_interval(now, previous, 0.98, 1.2), reading == exact)

    def test_trial_start_is_checked_on_the_selected_clock(self, wall):
        wall.return_value = EPOCH + 1
        start = (10000.022, EPOCH)
        for unix, first, before in ((False, 10000.017, 1e-11), (True, EPOCH, 1e-6)):
            for shift in (0, -before):
                with self.subTest(unix=unix, shift=shift):
                    chunk = [first + shift, first + 1]
                    proposed = read(10001.022, .005, chunk, wall=unix, start=start)
                    self.assertIs(proposed[1], unix if not shift else None)
                    self.assertIs(read(10001.022, .005, chunk, wall=unix)[1], unix)

    def test_sixth_tick_stays_ready_on_boundary_only(self, _wall):
        for local, offset, tail, direction in LIMITS:
            for outside in (0, 1e-9):
                with self.subTest(local=local, outside=outside):
                    stream = Mock()
                    source = Mock()
                    stream.resolve_byprop.return_value = [source]
                    source.source_id.return_value = "synthetic"
                    source.name.return_value = "MyNur EEG"
                    source.type.return_value = "EEG"
                    source.nominal_srate.return_value = RATE
                    source.channel_count.return_value = 1
                    source.as_xml.return_value = (
                        "<info><desc><channels><channel><label>CH1</label><type>EEG</type>"
                        "<unit>uV</unit></channel></channels></desc></info>"
                    )
                    inlet = stream.StreamInlet.return_value
                    inlet.info.return_value = source
                    inlet.time_correction.return_value = offset
                    # Lock onto LSL with five packets safely inside the limits.
                    earlier = [local + i + direction * 0.01 for i in range(-5, 0)]
                    stream.local_clock.side_effect = [*earlier, local, local + 1]
                    rows = [[25], [-25]] * (RATE // 2)
                    times = [stamps(tail + i) for i in range(-5, 0)]
                    times += [stamps(tail + direction * outside), stamps(EPOCH)]
                    inlet.pull_chunk.side_effect = [(rows, ts) for ts in times]
                    stop = Mock(spec=Event)
                    stop.is_set.return_value = False
                    stop.wait.side_effect = [False] * len(times) + [True]
                    with patch.object(signal, "_pylsl", return_value=stream):
                        frames = list(signal.frames("synthetic", "CH1", stop=stop))
                    self.assertEqual([f["valid"] for f in frames], [1, 2, 3, 4, 5, 0 if outside else 5, 0])
                    self.assertEqual(frames[5]["score"], None if outside else 0.5)
                    self.assertEqual(frames[6]["state"], "dropout")  # No swap to Unix.
                    inlet.close_stream.assert_called_once()


if __name__ == "__main__":
    unittest.main()
