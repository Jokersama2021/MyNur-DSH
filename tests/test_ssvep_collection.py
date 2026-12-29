# SPDX-License-Identifier: Apache-2.0
"""Exercise preflight, trial handshakes and local scoring with synthetic inputs."""

from copy import deepcopy
import json
from math import cos, sin, tau
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mynur_signal as signal
from ssvep import engine, live
from ssvep.collection import collect, scores_from_epochs
from ssvep.paradigm import make_plan
from ssvep.preflight import check_source, take_window
from ssvep.settings import normalize


SOURCE = "synthetic-private-identifier"


def epoch(frequency=8, count=100):
    return [[8 * sin(tau * frequency * i / 100), 12 * cos(tau * frequency * i / 100)]
            for i in range(count)]


def blocks(rows, size=25):
    return [rows[start:start + size] for start in range(0, len(rows), size)]


class CollectionTests(unittest.TestCase):
    def setUp(self):
        self.cfg = normalize(dict(sample_rate_hz=100, window_s=1, step_s=0.25,
                                  frequencies_hz=[8, 12]))
        self.plan = make_plan(self.cfg, runs=1)
        loader = patch.object(signal, "_pylsl", side_effect=AssertionError("Unexpected LSL access"))
        self.load = loader.start()
        self.addCleanup(loader.stop)

    def test_bounded_nondivisible_window_uses_most_recent_rows_and_closes(self):
        cfg = dict(self.cfg, step_s=0.29)
        expected = epoch(8, 116)
        closed = []

        def receive(config, source_id, *, trial):
            self.assertIs(trial, False)
            self.assertEqual((config, source_id), (cfg, SOURCE))
            try:
                for block in blocks(deepcopy(expected), 29):
                    yield block
                    for row in block:
                        row.clear()  # The driver reuses its receive buffer.
                self.fail("Read beyond the first complete window")
            finally:
                closed.append(True)

        with patch.object(live, "live_steps", receive):
            self.assertEqual(take_window(cfg, SOURCE), expected[-100:])
            self.assertEqual(closed, [True])

    def test_check_reports_only_reception_and_numeric_sanity(self):
        # A clean off-target tone still passes the input check.
        rows = epoch(18)
        self.assertLess(max(engine.scores(rows, self.cfg)), self.cfg["min_score"])
        with patch.object(live, "live_steps", return_value=iter(blocks(rows))):
            report = check_source(self.cfg, SOURCE)
        self.assertIs(report["passed"], True)
        self.assertEqual(report["samples"], 100)
        self.assertEqual(set(report), {"passed", "samples", "reason"})
        self.assertNotIn(SOURCE, json.dumps(report))

    def test_first_bad_step_or_early_end_stops_check_without_resuming(self):
        good = blocks(epoch())
        for bad in (None, good[0][:-1], [[0.0, 0.0]] * 25, [[float("nan"), 1.0]] * 25):
            closed = []

            def receive(*_, trial):
                try:
                    yield good[0]
                    yield bad
                    self.fail("A new packet cannot repair an interrupted trial")
                finally:
                    closed.append(True)

            with self.subTest(missing=bad is None), patch.object(live, "live_steps", receive):
                report = check_source(self.cfg, SOURCE)
                self.assertIs(report["passed"], False)
                self.assertEqual(report["samples"], 0)
                self.assertEqual(closed, [True])
        with patch.object(live, "live_steps", return_value=iter(good[:-1])):
            with self.assertRaises(ValueError):
                take_window(self.cfg, SOURCE)

    def test_whole_window_check_catches_an_unusable_signal_across_valid_steps(self):
        # Each block varies but there is no signal left after removing a linear trend.
        steps = blocks([[i, 2 * i] for i in range(100)])
        for step in steps:
            engine.validate_rows(step, self.cfg)
        with patch.object(live, "live_steps", return_value=iter(steps)):
            self.assertIs(check_source(self.cfg, SOURCE)["passed"], False)

    def test_transport_errors_do_not_identify_the_source_or_start_trials(self):
        ready = Mock()
        with patch.object(live, "live_steps", side_effect=RuntimeError(SOURCE)):
            report = check_source(self.cfg, SOURCE)
            self.assertIs(report["passed"], False)
            self.assertNotIn(SOURCE, report["reason"])
            with self.assertRaises(ValueError) as caught:
                collect(self.plan, self.cfg, SOURCE, ready=ready)
            self.assertNotIn(SOURCE, str(caught.exception))
        ready.assert_not_called()

    def test_interrupt_closes_the_inlet_and_a_failed_close_cannot_pass(self):
        closed = []

        def interrupted(*_, trial):
            try:
                yield epoch(count=25)
                raise KeyboardInterrupt
            finally:
                closed.append(True)

        def close_failed(*_, trial):
            try:
                yield from blocks(epoch())
            finally:
                raise OSError(SOURCE)

        with patch.object(live, "live_steps", interrupted), self.assertRaises(KeyboardInterrupt):
            take_window(self.cfg, SOURCE)
        self.assertEqual(closed, [True])
        with patch.object(live, "live_steps", close_failed):
            report = check_source(self.cfg, SOURCE)
        self.assertIs(report["passed"], False)
        self.assertNotIn(SOURCE, report["reason"])

    def test_changed_plan_or_parameters_fail_before_any_discovery(self):
        changed = deepcopy(self.plan)
        changed["trials"][0]["target"] = False
        for plan, cfg in ((changed, self.cfg), (self.plan, dict(self.cfg, min_margin=0.21))):
            with self.assertRaises(ValueError):
                collect(plan, cfg, SOURCE, ready=lambda _: True)
        for bad in (None, "", "  "):
            with self.assertRaises(ValueError):
                take_window(self.cfg, bad)
        self.load.assert_not_called()

    def test_confirmations_separate_real_adapter_subscriptions_and_output_only_scores(self):
        expected = deepcopy(self.plan)
        signals = [epoch(self.cfg["frequencies_hz"][t["target"]]) for t in self.plan["trials"]]
        windows = iter([epoch(18), *signals])
        events = []
        now = 100.0
        lsl, info = Mock(), Mock()
        self.load.side_effect = None
        self.load.return_value = lsl
        info.source_id.return_value = SOURCE
        info.name.return_value = "MyNur EEG"
        info.type.return_value = "EEG"
        info.nominal_srate.return_value = 100
        info.channel_count.return_value = 2
        info.as_xml.return_value = (
            "<info><desc><channels>"
            "<channel><label>CH1</label><type>EEG</type><unit>uV</unit></channel>"
            "<channel><label>CH2</label><type>EEG</type><unit>uV</unit></channel>"
            "</channels></desc></info>"
        )
        lsl.resolve_byprop.return_value = [info]
        lsl.local_clock.side_effect = lambda: now + 0.375

        def connect(source, **options):
            self.assertIs(source, info)
            self.assertIs(options["recover"], False)
            chunks = iter(blocks(next(windows)))

            def pull(timeout, max_samples):
                nonlocal now
                stamps = [now + i / 100 for i in range(25)]
                now += 0.25
                return next(chunks), stamps

            inlet = Mock()
            inlet.info.return_value = info
            inlet.time_correction.return_value = 0.375
            inlet.open_stream.side_effect = lambda **_: events.append("open")
            inlet.pull_chunk.side_effect = pull
            inlet.close_stream.side_effect = lambda: events.append("close")
            return inlet

        def ready(trial):
            events.append(dict(trial))
            trial.clear()
            return True

        lsl.StreamInlet.side_effect = connect
        data = collect(self.plan, self.cfg, SOURCE, ready=ready)
        first, second = expected["trials"]
        self.assertEqual(events, ["open", "close", first, "open", "close", second, "open", "close"])
        self.assertEqual(lsl.resolve_byprop.call_count, 3)
        self.assertEqual(data, dict(schema=1, origin="local", plan=expected, trials=[
            dict(trial, scores=engine.scores(rows, self.cfg))
            for trial, rows in zip(expected["trials"], signals)
        ]))
        self.assertEqual(self.plan, expected)
        self.assertNotIn(SOURCE, json.dumps(data, allow_nan=False))

    def test_exact_confirmation_and_no_partial_dataset_on_rejection_or_gap(self):
        for response in (False, None, 1, "yes", EOFError(), KeyboardInterrupt()):
            ready = Mock(side_effect=[True, response])
            error = type(response) if isinstance(response, BaseException) else ValueError
            with patch.object(live, "live_steps", side_effect=lambda *_, **kw: iter(blocks(epoch()))) as receive:
                with self.subTest(response=response), self.assertRaises(error):
                    collect(self.plan, self.cfg, SOURCE, ready=ready)
                self.assertEqual(receive.call_count, 2)  # Preflight and the first trial only.
                self.assertIs(receive.call_args.kwargs["trial"], True)
        with patch.object(live, "live_steps", side_effect=[
            iter(blocks(epoch())), iter(blocks(epoch())), iter([None]),
        ]), self.assertRaises(ValueError):
            collect(self.plan, self.cfg, SOURCE, ready=lambda _: True)

    def test_external_epochs_exact_length_unmarked_no_access_or_label_inference(self):
        plan = make_plan(self.cfg, markers=False, runs=1)
        rows = [epoch(), epoch(12)]
        data = scores_from_epochs(plan, self.cfg, iter(rows))
        self.assertEqual(data["origin"], "local")
        self.assertEqual([t["target"] for t in data["trials"]], [None, None])
        for bad in (None, rows[:1], rows + rows[:1], [rows[0], rows[1][:-1]], [rows[0], None]):
            with self.assertRaises(ValueError):
                scores_from_epochs(plan, self.cfg, bad)
        with patch.object(live, "live_steps", side_effect=[
            iter(blocks(epoch(18))), iter(blocks(rows[0])), iter(blocks(rows[1])),
        ]):
            received = collect(plan, self.cfg, SOURCE, ready=lambda trial: trial["target"] is None)
        self.assertEqual(received, data)
        self.load.assert_not_called()


if __name__ == "__main__":
    unittest.main()
