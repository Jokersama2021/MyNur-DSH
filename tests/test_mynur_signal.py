# SPDX-License-Identifier: Apache-2.0
"""Synthetic, offline tests. No hardware, network discovery or pylsl required."""

from contextlib import closing
import importlib.util
import math
from pathlib import Path
from threading import Event
import unittest
from unittest.mock import Mock, call, patch
import xml.etree.ElementTree as ET


spec = importlib.util.spec_from_file_location(
    "mynur_signal", Path(__file__).resolve().parents[1] / "mynur_signal.py",
)
sdk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sdk)

RATE = 250
UNIX_EPOCH = 1_800_000_000


def batch(second, amplitude=25):
    # The DC offset should disappear. Alternating samples give an exact RMS.
    values = [100 + amplitude, 100 - amplitude] * (RATE // 2)
    times = [second - 1 + i / RATE for i in range(RATE)]
    return values, times


def chunk(tick, origin):
    """One second of 13-column data whose last sample is 100 ms old at pull."""
    values, _ = batch(tick)
    stamps = [origin + tick - 0.1 - (RATE - 1 - i) / RATE for i in range(RATE)]
    return [[x] * 13 for x in values], stamps


class SignalConverterTests(unittest.TestCase):
    def test_score_is_a_rolling_mean_of_five_centered_rms_values(self):
        converter = sdk.SignalConverter(RATE)
        for tick, amplitude in enumerate((5, 10, 15, 20, 25, 30), 1):
            frame = converter.update(*batch(tick, amplitude), now=tick)
            self.assertEqual(frame, dict(
                tick=tick, state="warming" if tick < 5 else "ready",
                valid=min(5, tick), score={5: 0.3, 6: 0.4}.get(tick),
            ))
        self.assertEqual(converter.update(*batch(7, 200), now=7)["score"], 1.0)

    def test_poor_signal_clears_score_until_five_new_good_windows(self):
        for bad in (None, math.nan, math.inf, 2000, "25", False, "flat"):
            with self.subTest(bad=bad):
                converter = sdk.SignalConverter(RATE)
                for tick in range(1, 6):
                    converter.update(*batch(tick), now=tick)
                samples, times = batch(6)
                if bad == "flat":
                    samples = [99] * RATE
                else:
                    samples[10] = bad
                self.assertEqual(converter.update(samples, times, now=6), dict(
                    tick=6, state="poor_quality", valid=0, score=None,
                ))
                for tick in range(7, 12):
                    frame = converter.update(*batch(tick), now=tick)
                    self.assertEqual(frame["valid"], tick - 6)
                    self.assertEqual(frame["score"], 0.5 if tick == 11 else None)

    def test_missing_stale_future_and_discontinuous_samples(self):
        values, times = batch(6)
        for samples, stamps in (
            ([], []), (values, times[:-1]), (values[:20], times[:20]),
            (values, [t - 0.5 for t in times]), (values, [t + 0.1 for t in times]),
            (values, [math.nan] + times[1:]), (values, times[:1] + times[:-1]),
            (values, times[:100] + [t + 0.08 for t in times[100:]]),
            (values, [t - 0.04 for t in times]),
        ):
            with self.subTest(length=len(stamps), start=stamps[:1], end=stamps[-1:]):
                converter = sdk.SignalConverter(RATE)
                for tick in range(1, 6):
                    converter.update(*batch(tick), now=tick)
                result = converter.update(samples, stamps, now=6)
                self.assertEqual(result, dict(tick=6, state="dropout", valid=0, score=None))
                self.assertEqual(converter.update(*batch(7), now=7)["valid"], 1)

    def test_invalid_configuration(self):
        for invalid in (0, -1, math.nan, math.inf, True, "250", 10 ** 400):
            with self.subTest(rate=invalid), self.assertRaises(ValueError):
                sdk.SignalConverter(invalid)
        converter = sdk.SignalConverter(RATE)
        self.assertEqual(converter.update(None, None, now=1)["state"], "dropout")

    def test_inclusive_age_and_strict_order_at_both_clock_scales(self):
        for origin in (10_000, UNIX_EPOCH):
            values, stamps = batch(origin + 1)
            for age, valid in ((-0.020001, 0), (-0.02, 1), (0.2, 1), (0.200001, 0)):
                with self.subTest(origin=origin, age=age):
                    converter = sdk.SignalConverter(RATE)
                    result = converter.update(values, stamps, now=stamps[-1] + age)
                    self.assertEqual(result["valid"], valid)
            for gap, valid in ((0, 0), (0.05, 1), (0.050001, 0)):
                with self.subTest(origin=origin, gap=gap):
                    cut = 100
                    shifted = stamps[:cut] + [
                        stamps[cut - 1] + gap + i / RATE for i in range(RATE - cut)
                    ]
                    converter = sdk.SignalConverter(RATE)
                    result = converter.update(values, shifted, now=shifted[-1])
                    self.assertEqual(result["valid"], valid)

    def test_batch_size_duration_and_update_cadence_boundaries(self):
        for count in (84, 85, 115, 116):
            with self.subTest(count=count):
                converter = sdk.SignalConverter(100)
                stamps = [UNIX_EPOCH + i / 100 for i in range(count)]
                result = converter.update([(-1) ** i for i in range(count)], stamps, now=stamps[-1])
                self.assertEqual(result["valid"], int(85 <= count <= 115))
        for span, valid in ((0.849999, 0), (0.85, 1), (1.15, 1), (1.150001, 0)):
            with self.subTest(span=span):
                converter = sdk.SignalConverter(100)
                stamps = [UNIX_EPOCH + i * (span - 0.01) / 99 for i in range(100)]
                result = converter.update([1, -1] * 50, stamps, now=stamps[-1])
                self.assertEqual(result["valid"], valid)
        for delta, valid in ((0.979999, 0), (0.98, 2), (1.2, 2), (1.200001, 0)):
            with self.subTest(delta=delta):
                converter = sdk.SignalConverter(RATE)
                values, stamps = batch(UNIX_EPOCH + 1)
                # Keep the last sample's age strictly inside the bounds.
                now = stamps[-1] + (0.03 if delta < 1 else -0.01)
                self.assertEqual(converter.update(values, stamps, now=now)["valid"], 1)
                result = converter.update(*batch(UNIX_EPOCH + 2), now=now + delta)
                self.assertEqual(result["valid"], valid)


def synthetic_source(*, name="MyNur EEG", source_id="synthetic", manufacturer=None):
    info = Mock()
    info.name.return_value = name
    info.type.return_value = "EEG"
    info.uid.return_value = "outlet-1"
    info.source_id.return_value = source_id
    info.nominal_srate.return_value = RATE
    root = ET.fromstring("<info><desc><channels/></desc></info>")
    if manufacturer is not None:
        ET.SubElement(root.find("desc"), "manufacturer").text = manufacturer
    columns = [(f"CH{i}", "EEG", "uV") for i in range(1, 8)] + [
        ("ACC_X", "IMU", "g"), ("CH8", "EEG", "µV"), ("TRIGGER", "trigger", "mV"),
        ("Other", "EEG", "unknown"), ("Duplicate", "EEG", "uV"), ("Duplicate", "EEG", "uV"),
    ]
    for label, kind, unit in columns:
        node = ET.SubElement(root.find("./desc/channels"), "channel")
        for field, value in (("label", label), ("type", kind), ("unit", unit)):
            ET.SubElement(node, field).text = value
    info.as_xml.return_value = ET.tostring(root, encoding="unicode")
    info.channel_count.return_value = len(columns)
    return info


class LiveAdapterTests(unittest.TestCase):
    def setUp(self):
        self.source = synthetic_source()
        self.lsl = Mock()
        self.lsl.resolve_streams.return_value = [self.source]
        self.lsl.resolve_byprop.return_value = [self.source]
        self.inlet = self.lsl.StreamInlet.return_value
        self.inlet.info.return_value = self.source
        self.inlet.time_correction.return_value = 0.5
        lazy_import = patch.object(sdk, "_pylsl", return_value=self.lsl)
        self.load = lazy_import.start()
        self.addCleanup(lazy_import.stop)

    def replay(self, chunks, *, slow_tick=None):
        tick, elapsed = 0, 0.0

        def pull(**kwargs):
            nonlocal tick, elapsed
            tick += 1
            elapsed = 0.0
            return chunks[tick - 1]

        def correction(**kwargs):
            nonlocal elapsed
            if tick == slow_tick:
                elapsed += 0.15
            return 0.5

        self.inlet.pull_chunk.side_effect = pull
        self.inlet.time_correction.side_effect = correction
        self.lsl.local_clock.side_effect = lambda: tick + elapsed + 0.5
        stop = Mock(spec=Event)
        stop.is_set.return_value = False
        stop.wait.side_effect = [False] * len(chunks) + [True]
        with patch.object(sdk, "time", side_effect=lambda: UNIX_EPOCH + tick + elapsed):
            return list(sdk.frames("synthetic", "CH1", stop=stop))

    def test_corrected_now_includes_time_spent_waiting_for_sync(self):
        for origin in (0, UNIX_EPOCH):
            with self.subTest(origin=origin):
                results = self.replay([chunk(t, origin) for t in range(1, 11)], slow_tick=5)
                self.assertEqual([f["valid"] for f in results], [1, 2, 3, 4, 0, 1, 2, 3, 4, 5])
                self.assertEqual(results[4], dict(tick=5, state="dropout", valid=0, score=None))
                self.assertEqual(results[-1], dict(tick=10, state="ready", valid=5, score=0.5))

    @patch.object(sdk, "time", return_value=UNIX_EPOCH)
    def test_corrected_age_retains_original_clock_precision(self, _time):
        self.inlet.time_correction.return_value = 77123.375
        stop = Mock(spec=Event)
        stop.is_set.return_value = stop.wait.return_value = False
        rows, _ = chunk(1, 0)
        for local, tail, sign in ((77136.498, 12.923, -1), (77136.499, 13.144, 1)):
            self.lsl.local_clock.return_value = local
            for outside in (-1e-6, 0, 1e-9, 1e-6):
                last = tail + sign * outside
                stamps = [last - i / RATE for i in reversed(range(RATE))]
                self.inlet.pull_chunk.return_value = rows, stamps
                with self.subTest(local=local, outside=outside):
                    with closing(sdk.frames("synthetic", "CH1", stop=stop)) as stream:
                        self.assertEqual(next(stream)["valid"], int(outside <= 0))

    @patch.object(sdk, "time", return_value=UNIX_EPOCH + 1)
    def test_unreliable_first_clock_does_not_pin_timebase(self, _time):
        stop = Mock(spec=Event)
        stop.is_set.return_value = stop.wait.return_value = False
        rows, _ = chunk(1, 0)
        for reading, correction in ((2.0**60, 2.0**60), (math.nan, 0), (1.0, math.inf)):
            self.inlet.time_correction.side_effect = [0.5, correction, 0.5]
            self.lsl.local_clock.side_effect = [reading, 1.5]
            self.inlet.pull_chunk.side_effect = [(rows, [-i / RATE for i in reversed(range(RATE))]),
                                                 chunk(1, UNIX_EPOCH)]
            with self.subTest(clock=reading):
                with closing(sdk.frames("synthetic", "CH1", stop=stop)) as stream:
                    self.assertEqual([next(stream)["valid"] for _ in range(2)], [0, 1])

    def test_invalid_first_batch_cannot_pin_the_wrong_epoch(self):
        rows, stamps = chunk(1, 0)
        good = [chunk(t, UNIX_EPOCH) for t in range(2, 7)]
        for invalid in (([], []), (rows[:1], [0]), (rows[:1], [-1]), (rows[:1], [math.nan]),
                        (rows[:1], stamps[-1:]), (rows, [math.nan] + stamps[1:]),
                        ([[0] * 13] * RATE, stamps), ([[1]] * RATE, stamps)):
            with self.subTest(count=len(invalid[0]), tail=invalid[1][-1:]):
                results = self.replay([invalid, *good])
                self.assertEqual([f["valid"] for f in results], [0, 1, 2, 3, 4, 5])
                self.assertEqual(results[-1]["score"], 0.5)

    def test_chosen_clock_stays_pinned_across_a_gap(self):
        for first, other in ((0, UNIX_EPOCH), (UNIX_EPOCH, 0)):
            with self.subTest(first=first):
                results = self.replay([chunk(1, first), ([], []), chunk(3, other), chunk(4, first)])
                self.assertEqual([f["valid"] for f in results], [1, 0, 0, 1])

    def test_invalid_sync_never_opens_a_stream_and_cancellation_stops_retry(self):
        self.inlet.time_correction.return_value = math.nan
        with self.assertRaises(RuntimeError):
            next(sdk.frames("synthetic", "CH1"))
        self.assertEqual(self.inlet.time_correction.call_count, 8)
        self.inlet.open_stream.assert_not_called()
        self.inlet.close_stream.assert_called_once()
        stop = Event()

        def cancel(**kwargs):
            stop.set()
            return 0.5

        self.inlet.time_correction.side_effect = cancel
        self.assertEqual(list(sdk.frames("synthetic", "CH1", stop=stop)), [])
        self.inlet.open_stream.assert_not_called()
        self.assertEqual(self.inlet.close_stream.call_count, 2)

    def test_discovery_reads_only_metadata(self):
        for name in ("MyNur EEG", "EEG_Stream"):
            self.source.name.return_value = name
            self.assertEqual(sdk.list_sources(), [dict(
                name=name, source_id="synthetic", rate_hz=RATE,
                channels=[f"CH{i}" for i in range(1, 9)],
            )])
        self.inlet.open_stream.assert_not_called()
        self.inlet.pull_chunk.assert_not_called()
        self.assertEqual(self.inlet.close_stream.call_count, 2)
        self.source.channel_count.return_value += 1
        self.assertEqual(sdk.list_sources(), [])

    def test_discovery_reserves_time_for_later_sources(self):
        elapsed = 0.0
        stalled = [synthetic_source(source_id=key) for key in ("slow1", "slow2")]

        def resolve(wait_time):
            nonlocal elapsed
            elapsed += wait_time
            return [*stalled, self.source]

        def timeout_info(timeout):
            nonlocal elapsed
            elapsed += timeout
            raise RuntimeError("metadata unavailable")

        def connect(source, **kwargs):
            if source is self.source:
                return self.inlet
            inlet = Mock()
            inlet.info.side_effect = timeout_info
            return inlet

        self.lsl.resolve_streams.side_effect = resolve
        self.lsl.StreamInlet.side_effect = connect
        with patch.object(sdk, "monotonic", side_effect=lambda: elapsed):
            visible = sdk.list_sources(timeout=2.0)
        self.assertEqual([s["source_id"] for s in visible], ["synthetic"])
        self.assertLessEqual(elapsed, 2.0)
        self.inlet.open_stream.assert_not_called()

    def test_same_generic_name_checks_declared_manufacturer_and_exact_id(self):
        sources = {
            key: synthetic_source(name="EEG_Stream", source_id=key, manufacturer=maker)
            for key, maker in (("other", "OtherCompany"), ("studio", "EEG_Stdio"), ("old", None))
        }

        def connect(source, **kwargs):
            self.inlet.info.return_value = source
            return self.inlet

        self.lsl.resolve_streams.return_value = list(sources.values())
        self.lsl.StreamInlet.side_effect = connect
        self.assertCountEqual([s["source_id"] for s in sdk.list_sources()], ["studio", "old"])
        self.lsl.resolve_byprop.return_value = [sources["other"]]
        with self.assertRaises(ValueError):
            next(sdk.frames("other", "CH1"))
        self.inlet.open_stream.assert_not_called()
        stop = Mock(spec=Event)
        stop.is_set.return_value = False
        stop.wait.return_value = True
        for key in ("studio", "old"):
            self.lsl.resolve_byprop.return_value = [sources[key]]
            self.assertEqual(list(sdk.frames(key, "CH1", stop=stop)), [])
            self.assertIs(self.lsl.StreamInlet.call_args.args[0], sources[key])
        self.assertEqual(self.inlet.open_stream.call_count, 2)

    def test_explicit_binding_and_unambiguous_identity_required(self):
        for source_id, channel in (("", "CH1"), ("synthetic", "")):
            with self.assertRaises(ValueError):
                next(sdk.frames(source_id, channel))
        stopped = Event()
        stopped.set()
        self.assertEqual(list(sdk.frames("synthetic", "CH1", stop=stopped)), [])
        self.load.assert_not_called()
        for label in ("TRIGGER", "ACC_X", "Other", "Duplicate", "ch1", "absent"):
            with self.subTest(label=label), self.assertRaises(ValueError):
                next(sdk.frames("synthetic", label))
        with self.assertRaises(ValueError):
            next(sdk.frames("different-id", "CH1"))
        replacement = synthetic_source()
        replacement.uid.return_value = "outlet-2"
        self.inlet.info.return_value = replacement
        with self.assertRaises(ValueError):
            next(sdk.frames("synthetic", "CH1"))
        self.lsl.resolve_byprop.return_value = [self.source, synthetic_source()]
        self.lsl.resolve_streams.return_value = self.lsl.resolve_byprop.return_value
        self.assertEqual(sdk.list_sources(), [])
        with self.assertRaises(ValueError):
            next(sdk.frames("synthetic", "CH1"))
        self.inlet.open_stream.assert_not_called()

    def test_renamed_studio_stream_requires_standard_id_and_eeg_metadata(self):
        self.source.name.return_value = "游戏输入 A"
        studio_id = "mynur-studio-1234abcd"
        self.source.source_id.return_value = studio_id
        self.assertEqual(sdk.list_sources()[0]["name"], "游戏输入 A")
        stop = Mock(spec=Event)
        stop.is_set.return_value = False
        stop.wait.return_value = True
        self.assertEqual(list(sdk.frames(studio_id, "CH1", stop=stop)), [])
        self.inlet.open_stream.assert_called_once()

        for source_id, kind in (("custom", "EEG"), ("mynur-studio-", "EEG"), (studio_id, "IMU")):
            with self.subTest(source_id=source_id, kind=kind):
                self.source.source_id.return_value = source_id
                self.source.type.return_value = kind
                self.assertEqual(sdk.list_sources(), [])
                with self.assertRaises(ValueError):
                    next(sdk.frames(source_id, "CH1", stop=stop))
        self.inlet.open_stream.assert_called_once()

    def test_selected_column_clock_correction_and_lost_source(self):
        chunks = []
        for tick in range(1, 6):
            values, stamps = batch(tick)
            chunks.append(([[0] * 8 + [x] + [0] * 4 for x in values], stamps))
        self.inlet.time_correction.side_effect = [RuntimeError("sync pending")] + [0.5] * 6
        self.inlet.pull_chunk.side_effect = chunks + [RuntimeError("disconnected")]
        self.lsl.local_clock.side_effect = [t + 0.5 for t in range(1, 7)]
        stop = Mock(spec=Event)
        stop.is_set.return_value = stop.wait.return_value = False
        with patch.object(sdk, "monotonic", return_value=0.0):
            results = list(sdk.frames("synthetic", "CH8", stop=stop))
        self.assertEqual(results[4], dict(tick=5, state="ready", valid=5, score=0.5))
        self.assertEqual(results[5], dict(tick=6, state="dropout", valid=0, score=None))
        self.assertEqual(stop.wait.call_args_list, [call(1.0)] * 6)
        self.assertIs(self.lsl.StreamInlet.call_args.kwargs["recover"], False)
        self.inlet.close_stream.assert_called_once()

    def test_caller_work_counts_towards_the_next_sample_window(self):
        elapsed = 0.0
        offset = 0
        counts = []

        def wait(delay):
            nonlocal elapsed
            self.assertGreaterEqual(delay, 0)
            elapsed += delay
            return False

        def pull_chunk(timeout, max_samples):
            nonlocal offset
            end = round(elapsed * RATE)
            counts.append(end - offset)
            rows = [[25 if i % 2 else -25] + [0] * 12 for i in range(offset, end)]
            stamps = [i / RATE for i in range(offset, end)]
            offset = end
            return rows, stamps

        stop = Mock(spec=Event)
        stop.is_set.return_value = False
        stop.wait.side_effect = wait
        self.lsl.local_clock.side_effect = lambda: elapsed + 0.5
        self.inlet.pull_chunk.side_effect = pull_chunk
        with patch.object(sdk, "monotonic", side_effect=lambda: elapsed), \
                closing(sdk.frames("synthetic", "CH1", stop=stop)) as stream:
            for tick in range(1, 6):
                frame = next(stream)
                self.assertEqual(frame["valid"], tick)
                if tick < 5:
                    elapsed += 0.2  # The application spends 200 ms updating its UI.
            self.assertEqual(counts, [RATE] * 5)
            self.assertEqual(frame["score"], 0.5)
            elapsed += 1.4  # A genuinely late read still invalidates the window.
            self.assertEqual(next(stream)["state"], "dropout")
            self.assertEqual(next(stream)["valid"], 1)
            self.assertEqual(counts[-2:], [350, RATE])

    def test_studio_unix_clock_stale_or_rebased_input_cannot_score(self):
        epoch = 1_800_000_000
        chunks = []
        for tick in range(1, 8):
            values, stamps = batch(tick)
            offset = epoch if tick < 6 else epoch - 5 if tick == 6 else 0
            chunks.append(([[x] * 13 for x in values], [s + offset for s in stamps]))
        self.inlet.pull_chunk.side_effect = chunks
        self.lsl.local_clock.side_effect = [tick + 0.5 for tick in range(1, 8)]
        stop = Mock(spec=Event)
        stop.is_set.return_value = False
        stop.wait.side_effect = [False] * 7 + [True]
        with patch.object(sdk, "time", side_effect=[epoch + t for t in range(1, 8)]):
            results = list(sdk.frames("synthetic", "CH1", stop=stop))
        self.assertEqual(results[4], dict(tick=5, state="ready", valid=5, score=0.5))
        for frame in results[5:]:
            self.assertEqual((frame["state"], frame["score"]), ("dropout", None))

    def test_cancel_during_wait_closes_without_pulling_samples(self):
        stop = Mock(spec=Event)
        stop.is_set.return_value = False
        stop.wait.return_value = True
        self.assertEqual(list(sdk.frames("synthetic", "CH1", stop=stop)), [])
        self.inlet.pull_chunk.assert_not_called()
        self.inlet.close_stream.assert_called_once()


if __name__ == "__main__":
    unittest.main()
