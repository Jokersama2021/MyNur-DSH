# SPDX-License-Identifier: Apache-2.0
"""Simulated LSL discovery, packets and clocks. Never import pylsl."""

from collections import deque
import math
from pathlib import Path
import sys
from threading import Event
import unittest
from unittest.mock import Mock, patch

with patch.object(sys, "path", [str(Path(__file__).resolve().parents[1]), *sys.path]):
    import mynur_signal as signal
    from ssvep.decision import Controller
    from ssvep.live import _continuous, live_steps
    from ssvep.synthetic import steps


EPOCH = 1_800_000_000
SOURCE = "synthetic"


class PacketTimingTests(unittest.TestCase):
    def test_interpolated_chunk_edges_on_both_clocks(self):
        # Observed with liblsl, 5 rows per packet at 250 Hz, alternating
        # 0 and 2 ms of packet timestamp offset. Units below are milliseconds.
        for base, measured_ms in ((12_000_000, 1.9999966025352478), (EPOCH, 6.000280380249023)):
            first = base + measured_ms / 1000
            self.assertEqual((first - base) * 1000, measured_ms)
            rows = [first + i / 250 for i in range(125)]
            with self.subTest(base=base):
                self.assertTrue(_continuous(rows, 250, base))
                self.assertTrue(_continuous([base, *rows[:-1]], 250, None))

    def test_one_microsecond_is_the_total_allowance(self):
        # Both rounded Unix gaps exceed the cap by less than one clock tick.
        # Adding a clock tick on top of the allowance would accept them.
        for gap in (0.0019989, 0.0060012):
            stamps = [EPOCH + gap + i / 250 for i in range(125)]
            self.assertFalse(_continuous(stamps, 250, EPOCH))

    def test_real_missing_or_invalid_intervals_still_break_continuity(self):
        # ±2.01 ms packet offsets, a missing sample, and nonfinite readings.
        for gap in (0.00199, 0.00601, 0.008, math.nan, math.inf, -math.inf):
            with self.subTest(gap=gap):
                stamps = [100.0 + gap + i / 250 for i in range(125)]
                self.assertFalse(_continuous(stamps, 250, 100.0))
                self.assertFalse(_continuous([100.0, *stamps[:-1]], 250, None))


def outlet(rate=250):
    info = Mock()
    info.name.return_value = "MyNur EEG"
    info.type.return_value = "EEG"
    info.source_id.return_value = SOURCE
    info.uid.return_value = "first-outlet"
    info.nominal_srate.return_value = rate
    columns = [
        ("CH2", "EEG", "µV"), ("TRIGGER", "trigger", "mV"), ("ACC", "IMU", "g"),
        ("CH1", "EEG", "uV"), ("CH3", "EEG", "mV"), ("dup", "EEG", "uV"), ("dup", "EEG", "uV"),
    ]
    info.channel_count.return_value = len(columns)
    xml = "".join(
        f"<channel><label>{label}</label><type>{kind}</type><unit>{unit}</unit></channel>"
        for label, kind, unit in columns
    )
    info.as_xml.return_value = f"<info><desc><channels>{xml}</channels></desc></info>"
    return info


class LiveStepsTests(unittest.TestCase):
    def setUp(self):
        self.now, self.packets = 100.0, deque()
        self.source = outlet()
        self.lsl = Mock()
        self.lsl.resolve_byprop.return_value = [self.source]
        self.lsl.local_clock.side_effect = lambda: self.now + 0.375
        self.inlet = self.lsl.StreamInlet.return_value
        self.inlet.info.return_value = self.source
        self.inlet.time_correction.return_value = 0.375
        self.inlet.pull_chunk.side_effect = self.pull
        load = patch.object(signal, "_pylsl", return_value=self.lsl)
        self.load = load.start()
        self.addCleanup(load.stop)
        for path, read in (("ssvep.live.monotonic", lambda: self.now),
                           ("mynur_signal.time", lambda: EPOCH + self.now)):
            clock = patch(path, side_effect=read)
            clock.start()
            self.addCleanup(clock.stop)

    def stream(self, **options):
        iterator = live_steps(options, SOURCE)
        self.addCleanup(iterator.close)
        return iterator

    def packet(self, count=125, *, epoch=0, offset=0, samples=None):
        rate = self.source.nominal_srate()
        start = self.packets[-1][0] if self.packets else self.now
        if samples is None:
            samples = [(i, -i) for i in range(count)]
        rows = [[b, 77, math.nan, a, 8, 9, 10] for a, b in samples]
        times = [epoch + start + offset + i / rate for i in range(count)]
        self.packets.append((start + count / rate, rows, times))
        return rows, times

    def pull(self, timeout, max_samples):
        self.assertTrue(0 < timeout <= 0.05)
        if not self.packets:
            self.now += timeout
            return [], []
        self.now, rows, times = self.packets.popleft()
        self.assertLessEqual(len(rows), max_samples)
        return rows, times

    def test_cancel_or_invalid_selection_before_discovery(self):
        stop = Event()
        stop.set()
        self.assertEqual(list(live_steps({}, SOURCE, stop=stop)), [])
        for key in (None, "", "  ", SOURCE + "\0other"):
            with self.assertRaises(ValueError):
                next(live_steps({}, key))
        with self.assertRaises(ValueError):
            next(self.stream(channels=["CH1", "CH1"]))
        self.load.assert_not_called()

    def test_exact_unique_outlet_rate_and_channel_metadata(self):
        other = outlet()
        other.source_id.return_value = "other"
        for found in ([], [other], [self.source, outlet()], [outlet(250.01)]):
            self.lsl.resolve_byprop.return_value = found
            with self.assertRaises(ValueError):
                next(self.stream())
        self.lsl.StreamInlet.assert_not_called()
        self.lsl.resolve_byprop.return_value = [self.source]
        for label in ("ch1", "absent", "CH3", "dup", "TRIGGER", "ACC"):
            with self.subTest(label=label), self.assertRaises(ValueError):
                next(self.stream(channels=["CH1", label]))
        replacement = outlet()
        replacement.uid.return_value = "new"
        for full in (outlet(249.999), replacement):
            self.inlet.info.return_value = full
            with self.assertRaises(ValueError):
                next(self.stream())
        self.inlet.open_stream.assert_not_called()

    def test_late_peer_with_same_id_blocks_both_live_receivers_before_subscribing(self):
        peer = outlet()
        peer.uid.return_value = "second-outlet"

        def discover(prop, value, *, minimum, timeout):
            self.assertEqual((prop, value, minimum), ("source_id", SOURCE, 2))
            return [self.source, peer] if timeout >= 0.501 else [self.source]

        self.lsl.resolve_byprop.side_effect = discover
        for stream in (signal.frames(SOURCE, "CH1"), self.stream()):
            with self.assertRaisesRegex(ValueError, "exactly one"):
                next(stream)
        self.lsl.StreamInlet.assert_not_called()

    def test_partial_packets_exact_rounding_column_order_and_cleanup(self):
        self.source.nominal_srate.return_value = 100
        self.packet(11)
        self.packet(18)
        stream = self.stream(sample_rate_hz=100, step_s=0.29)
        self.assertEqual(next(stream), [[i, -i] for n in (11, 18) for i in range(n)])
        self.lsl.resolve_byprop.assert_called_once_with("source_id", SOURCE, minimum=2, timeout=1.0)
        self.assertFalse(self.lsl.StreamInlet.call_args.kwargs["recover"])
        self.assertEqual([c.kwargs["max_samples"] for c in self.inlet.pull_chunk.call_args_list], [29, 18])
        stream.close()
        self.inlet.close_stream.assert_called_once()

    def test_trial_rejects_fresh_tails_with_preconfirmation_samples_on_both_clocks(self):
        for epoch in (0, EPOCH):
            for trial, offset, accepted in ((True, 0, True), (True, -0.00001, False),
                                             (True, -0.15, False), (False, -0.15, True)):
                with self.subTest(epoch=epoch, trial=trial, offset=offset):
                    self.packet(epoch=epoch, offset=offset)
                    stream = live_steps({}, SOURCE, trial=trial)
                    try:
                        self.assertIs(next(stream) is not None, accepted)
                    finally:
                        stream.close()

    def test_outage_resets_real_controller_and_requires_new_full_window(self):
        stream = self.stream()
        controller = Controller({})
        for _ in range(2):
            trial = steps({})
            states = []
            for _ in range(5):
                self.packet(samples=next(trial))
                states.append(controller.push(next(stream))["state"])
            self.assertEqual(states, ["warming"] * 3 + ["confirming", "active"])
            self.packet(30)
            self.assertEqual(controller.push(next(stream))["state"], "dropout")

    def test_malformed_rows_and_bad_timing_never_pass_partial_data(self):
        stream = self.stream()
        rows, times = self.packet()
        rows[17].pop()
        rows, times = self.packet()
        rows[19][0] = math.nan
        self.packet()[1].pop()
        for bad in (math.inf, None, "missing"):
            self.packet()[1][9] = bad
        stamps = self.packet()[1]
        stamps[5] = stamps[4]
        stamps = self.packet()[1]
        stamps[51:] = [t + 1 / 250 for t in stamps[51:]]
        stamps = self.packet()[1]
        stamps[:] = [stamps[0] + i / 240 for i in range(125)]
        self.packet(offset=-0.4)
        self.packet(offset=0.1)
        for _ in range(len(self.packets)):
            self.assertIsNone(next(stream))
        self.packet()
        self.assertEqual(len(next(stream)), 125)
        self.packet(offset=1 / 250)  # One missing row between otherwise valid steps.
        self.assertIsNone(next(stream))

    def test_invalid_first_packet_cannot_pin_clock_and_outage_cannot_switch_it(self):
        for chosen, wrong in ((0, EPOCH), (EPOCH, 0)):
            with self.subTest(chosen=chosen):
                stream = self.stream()
                self.packet(epoch=wrong, offset=-100)
                self.packet(epoch=wrong)[1][2] = math.nan
                self.packet(epoch=chosen)
                self.assertIsNone(next(stream))
                self.assertIsNone(next(stream))
                self.assertEqual(len(next(stream)), 125)
                self.assertIsNone(next(stream))  # No samples, continuity reset.
                self.packet(epoch=wrong)
                self.assertIsNone(next(stream))
                self.packet(epoch=chosen)
                self.assertEqual(len(next(stream)), 125)
                stream.close()

    def test_offset_estimation_latency_counts_and_loss_ends_subscription(self):
        def correction(timeout):
            self.now += 0.25
            return 0.375

        self.inlet.time_correction.side_effect = correction
        stream = self.stream()
        self.packet()
        self.assertIsNone(next(stream))
        self.inlet.pull_chunk.side_effect = RuntimeError("lost outlet")
        self.assertEqual(list(stream), [None])
        self.inlet.close_stream.assert_called_once()
        self.lsl.resolve_byprop.assert_called_once()

    def test_corrected_age_at_inclusive_limits_and_invalid_first_packet(self):
        self.inlet.time_correction.return_value = 77123.375
        self.lsl.local_clock.side_effect = None
        for local, tail, sign in ((77136.498, 12.923, -1), (77136.499, 13.144, 1)):
            self.lsl.local_clock.return_value = local
            for outside in (-1e-6, 0, 1e-9, 1e-6):
                with self.subTest(local=local, outside=outside):
                    stream = self.stream()
                    last = tail + sign * outside
                    stamps = self.packet()[1]
                    stamps[:] = [last - i / 250 for i in reversed(range(len(stamps)))]
                    self.assertEqual(next(stream) is not None, outside <= 0)
                    if outside > 0:
                        self.packet(epoch=EPOCH)
                        self.assertEqual(len(next(stream)), 125)
                    stream.close()

    def test_cancellation_during_receive_never_forwards_a_late_step(self):
        stop = Event()

        def cancelled(**kwargs):
            stop.set()
            return self.pull(**kwargs)

        self.packet()
        self.inlet.pull_chunk.side_effect = cancelled
        self.assertEqual(list(live_steps({}, SOURCE, stop=stop)), [])
        self.inlet.close_stream.assert_called_once()


if __name__ == "__main__":
    unittest.main()
