# SPDX-License-Identifier: Apache-2.0
"""Offline checks for LSL layouts that include auxiliary columns."""

import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock, patch
import xml.etree.ElementTree as ET


spec = importlib.util.spec_from_file_location(
    "mynur_signal", Path(__file__).resolve().parents[1] / "mynur_signal.py",
)
sdk = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sdk)


def eeg(count):
    return [(f"CH{i + 1}", "EEG", "uV") for i in range(count)]


def imu(count):
    return [(f"Axis{i}", "IMU", "g") for i in range(count)]


TRIGGER = ("TRIGGER", "trigger", "mV")


def source(columns):
    info = Mock()
    info.name.return_value = "MyNur EEG"
    info.source_id.return_value = "synthetic"
    info.uid.return_value = "fixture"
    info.type.return_value = "EEG"
    info.nominal_srate.return_value = 250
    info.channel_count.return_value = len(columns)
    root = ET.fromstring("<info><desc><channels/></desc></info>")
    for values in columns:
        node = ET.SubElement(root.find("desc/channels"), "channel")
        for key, value in zip(("label", "type", "unit"), values):
            ET.SubElement(node, key).text = value
    info.as_xml.return_value = ET.tostring(root, encoding="unicode")
    return info


class WideLayoutTests(unittest.TestCase):
    def discover(self, columns):
        info, lsl = source(columns), Mock()
        lsl.resolve_streams.return_value = [info]
        lsl.resolve_byprop.return_value = [info]
        inlet = lsl.StreamInlet.return_value
        inlet.info.return_value = info
        with patch.object(sdk, "_pylsl", return_value=lsl):
            found = sdk.list_sources()
            if not found:
                with self.assertRaises(ValueError):
                    next(sdk.frames("synthetic", "CH1"))
        inlet.open_stream.assert_not_called()
        inlet.pull_chunk.assert_not_called()
        if len(columns) > 77:
            lsl.StreamInlet.assert_not_called()
        else:
            self.assertEqual(inlet.close_stream.call_count, lsl.StreamInlet.call_count)
        return found

    def test_repeated_scalar_fields_cannot_change_meaning_by_xml_order(self):
        for key, value in (("type", "IMU"), ("unit", "mV"), ("label", "IMU1")):
            for first in (False, True):
                with self.subTest(field=key, first=first):
                    info = source(eeg(2))
                    xml = ET.fromstring(info.as_xml())
                    node = xml.find("desc/channels/channel")
                    extra = ET.Element(key)
                    extra.text = value
                    node.insert(0 if first else len(node), extra)
                    info.as_xml.return_value = ET.tostring(xml, encoding="unicode")
                    with self.assertRaisesRegex(ValueError, "Ambiguous"):
                        sdk._channels(info)

    def test_duplicate_manufacturer_cannot_select_an_ambiguous_legacy_stream(self):
        info = source(eeg(1))
        info.name.return_value = "EEG_Stream"
        xml = ET.fromstring(info.as_xml())
        for maker in ["EEG_Stdio", "unknown"]:
            ET.SubElement(xml.find("desc"), "manufacturer").text = maker
        info.as_xml.return_value = ET.tostring(xml, encoding="unicode")
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            sdk._channels(info)

    def test_64_eeg_with_optional_imu_and_trigger(self):
        for extras in ([TRIGGER], imu(12), imu(12) + [TRIGGER]):
            with self.subTest(extra_columns=len(extras)):
                found = self.discover(eeg(64) + extras)
                self.assertEqual(len(found), 1)
                self.assertEqual(found[0]["channels"], [label for label, _, _ in eeg(64)])

    def test_preserves_original_indices_and_rejects_bad_labels_or_units(self):
        columns = eeg(64)[::-1]
        columns[1] = ("bad", "EEG", "mV")
        columns[2] = columns[3]
        columns = [TRIGGER, *columns[:4], *imu(12), *columns[4:]]
        selected = sdk._channels(source(columns))
        self.assertEqual(selected, {columns[i][0]: i for i in [1, *range(17, 77)]})

    def test_only_declared_auxiliary_columns_can_extend_the_layout(self):
        for columns in (
            eeg(65), eeg(64) + [("TRIGGER", "EEG", "mV")], eeg(64) + [eeg(1)[0]],
            eeg(64) + [("other", "misc", "g")], eeg(64) + [("unknown", "", "")],
            eeg(52) + imu(13), eeg(63) + [TRIGGER, TRIGGER], eeg(65) + imu(12) + [TRIGGER],
        ):
            with self.subTest(width=len(columns), tail=columns[-1]):
                self.assertEqual(self.discover(columns), [])

    def test_narrow_layout_keeps_ignoring_unknown_auxiliary_types(self):
        found = self.discover(eeg(2) + [("status", "other", "")])
        self.assertEqual(found[0]["channels"], ["CH1", "CH2"])


if __name__ == "__main__":
    unittest.main()
