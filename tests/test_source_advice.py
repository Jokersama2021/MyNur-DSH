# SPDX-License-Identifier: Apache-2.0
"""Opt-in local advice for standalone projects. No pylsl, sockets or device."""
from contextlib import redirect_stderr
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import runpy
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import mynur_signal as sdk
from ssvep import live, preflight
from ssvep.settings import normalize

ID = "mynur-studio-private"
CLI = runpy.run_path(str(ROOT / "starter" / "experiment.py"))["_run"]


def outlet(rate, columns):
    root = ET.fromstring("<info><desc><channels/></desc></info>")
    for column in columns:
        node = ET.SubElement(root.find("desc/channels"), "channel")
        if isinstance(column, str):
            column = (column, "EEG", "uV")
        for key, value in zip(("label", "type", "unit"), column):
            ET.SubElement(node, key).text = value
    info = Mock()
    info.source_id.return_value = ID
    info.uid.return_value = "private-instance"
    info.name.return_value = "private-room"
    info.type.return_value = "EEG"
    info.channel_count.return_value = len(columns)
    info.nominal_srate.return_value = rate
    info.as_xml.return_value = ET.tostring(root, encoding="unicode")
    return info


class SourceAdviceTests(unittest.TestCase):
    def setUp(self):
        self.cfg = normalize({})
        self.bus = Mock()
        self.inlet = self.bus.StreamInlet.return_value
        self.bus.resolve_streams.side_effect = AssertionError("Must not scan other sources")
        loader = patch.object(sdk, "_pylsl", return_value=self.bus)
        loader.start()
        self.addCleanup(loader.stop)

    def select(self, rate=500., columns=("CH1", "CH2")):
        source = outlet(rate, columns)
        self.bus.resolve_byprop.return_value = [source]
        self.inlet.info.return_value = source
        return source

    def check(self):
        original = deepcopy(self.cfg)
        stderr = StringIO()
        with redirect_stderr(stderr):
            status = CLI(SimpleNamespace(step="check", source_id=ID), self.cfg)
        self.assertEqual(status, 1)
        self.assertEqual(self.cfg, original)
        for call in self.bus.resolve_byprop.call_args_list:
            self.assertEqual(call.args, ("source_id", ID))
            self.assertEqual(call.kwargs["minimum"], 2)
        self.inlet.open_stream.assert_not_called()
        self.inlet.pull_chunk.assert_not_called()
        self.assertEqual(self.inlet.close_stream.call_count, self.bus.StreamInlet.call_count)
        text = stderr.getvalue()
        for field in (ID, "private-instance", "private-room", "source_id", "Traceback"):
            self.assertNotIn(field, text)
        return text

    def advice(self):
        text = self.check()
        self.assertIn("config.json", text)
        fields = json.loads(text.splitlines()[-1])
        normalize({**self.cfg, **fields})
        return fields

    def test_rate_only_preserves_commands_and_reordered_channels(self):
        for rate in (100, 500., 1000, 2048):
            with self.subTest(rate=rate):
                self.select(rate, ("CH8", "CH2", "CH1"))
                self.assertEqual(self.advice(), {"sample_rate_hz": int(rate)})

    def test_suggests_only_unique_microvolt_eeg_and_keeps_matching_positions(self):
        self.select(250, (("TRIGGER", "trigger", "mV"), ("Pitch", "IMU", "uV"),
                          ("CH1", "EEG", "mV"), "dup", "dup", "CH2", ("枕区", "EEG", "µV")))
        self.assertEqual(self.advice(), {"channels": ["枕区", "CH2"]})
        self.select(1000, ("CH5",))
        self.assertEqual(self.advice(), {"channels": ["CH5"], "sample_rate_hz": 1000})

    def test_fractional_step_or_window_rounds_up_to_whole_samples(self):
        self.cfg = normalize(dict(window_s=1.5))
        self.select(125)
        self.assertEqual(self.advice(), {"sample_rate_hz": 125, "step_s": 63/125, "window_s": 188/125})

    def test_no_invalid_suggestion_or_unrequested_target_change(self):
        for rate in (99, 249.75, 2049):
            self.select(rate)
            text = self.check()
            self.assertIn("2048", text)
            self.assertNotIn("{", text)
        self.cfg = normalize(dict(frequencies_hz=[30, 40]))
        self.select(100)
        text = self.check()
        self.assertIn("harmonics", text)
        self.assertNotIn("{", text)

    def test_no_valid_columns_or_changed_identity(self):
        self.select(500, (ID, "a"*33, "A\nB", ("Z", "EEG", "V")))
        self.assertIn("微伏", self.check())
        self.select()
        self.inlet.info.return_value = outlet(500, ("CH1", "CH2"))
        self.inlet.info.return_value.uid.return_value = "replacement"
        self.assertNotIn("{", self.check())

    def test_absent_or_ambiguous_id_never_opens_an_inlet(self):
        one = self.select()
        for identified in ([], [one, one]):
            self.bus.resolve_byprop.return_value = identified
            self.assertIn("--list-sources", self.check())
            self.bus.StreamInlet.assert_not_called()

    def test_regular_api_and_data_gap_do_not_ask_for_metadata_advice(self):
        self.select()
        result = preflight.check_source(self.cfg, ID)
        self.assertFalse(result["passed"])
        self.assertNotIn("config.json", result["reason"])
        self.assertEqual(self.bus.resolve_byprop.call_count, 1)
        with patch.object(live, "live_steps", return_value=iter([None])):
            self.assertIn("中断", self.check())
        self.assertEqual(self.bus.resolve_byprop.call_count, 1)

    def test_mixed_versions_fail_without_opening_or_claiming_success(self):
        with patch.object(preflight, "check_source", lambda cfg, sid: {"passed": True}):
            self.assertIn("版本", self.check())
        with patch.object(live, "live_steps", lambda cfg, sid: iter(())):
            self.assertIn("版本", self.check())
        self.bus.resolve_byprop.assert_not_called()


if __name__ == "__main__":
    unittest.main()
