# SPDX-License-Identifier: Apache-2.0
"""Offline configuration tests. No stream or stimulation is involved."""

import json
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ssvep.settings import DEFAULTS, SETTINGS_SCHEMA, load_config, normalize


class SettingsTests(unittest.TestCase):
    def test_partial_schema_and_defaults_agree(self):
        expected = {
            "sample_rate_hz": 250, "channels": ["CH1", "CH2"],
            "frequencies_hz": [8, 10, 12, 15], "commands": ["left", "right", "up", "down"],
            "window_s": 2, "step_s": 0.5, "harmonics": 2, "min_score": 0.55,
            "min_margin": 0.10, "confirm_windows": 2, "adapter": "grid",
        }
        self.assertEqual(DEFAULTS, expected)
        self.assertEqual(normalize({}), expected)
        self.assertEqual(load_config("{}"), expected)
        schema = json.loads(json.dumps(SETTINGS_SCHEMA, allow_nan=False))
        self.assertEqual(schema["type"], "object")
        self.assertFalse(schema.get("required"))
        self.assertFalse(schema["additionalProperties"])
        fields = schema["properties"]
        self.assertEqual({key: field["default"] for key, field in fields.items()}, expected)
        for key, low, high in (("channels", 1, 8), ("commands", 2, 6), ("frequencies_hz", 2, 6)):
            field = fields[key]
            self.assertEqual((field["minItems"], field["maxItems"]), (low, high))
            self.assertTrue(field["uniqueItems"])
            self.assertIsNot(SETTINGS_SCHEMA["properties"][key]["default"], DEFAULTS[key])
        self.assertEqual(fields["adapter"]["enum"], ["grid", "console"])
        self.assertEqual(fields["min_margin"]["exclusiveMinimum"], 0)
        self.assertEqual(fields["min_score"]["exclusiveMinimum"], 0)

    def test_fresh_lists_keep_input_order_and_exact_labels(self):
        options = {"channels": ["枕 区", "O1"], "frequencies_hz": [12, 8], "commands": ["down", "left"]}
        result = normalize(options)
        self.assertEqual(normalize(result), result)
        self.assertEqual(load_config(json.dumps(options, ensure_ascii=False)), result)
        for key, value in options.items():
            self.assertEqual(result[key], value)
            self.assertIsNot(result[key], value)
            self.assertIsNot(normalize({})[key], DEFAULTS[key])
            result[key].clear()
            self.assertEqual(len(value), 2)

    def test_implicit_commands_and_explicit_console_labels(self):
        self.assertEqual(normalize({"frequencies_hz": [11, 9]})["commands"], ["left", "right"])
        self.assertEqual(normalize({"frequencies_hz": [11, 9, 7]})["commands"], ["left", "right", "up"])
        custom = {"adapter": "console", "frequencies_hz": [5, 6, 7, 8, 9, 45],
                  "commands": ["a" * 24, "b-2", "c_3", "d4", "e", "f"]}
        self.assertEqual(normalize(custom)["commands"], custom["commands"])
        with self.assertRaisesRegex(ValueError, "commands"):
            normalize({"adapter": "console", "frequencies_hz": custom["frequencies_hz"]})
        with self.assertRaisesRegex(ValueError, "console"):
            normalize({**custom, "adapter": "grid"})

    def test_valid_boundaries(self):
        for options in (
            {"sample_rate_hz": 100, "channels": ["O1"], "window_s": 1, "step_s": 0.1,
             "harmonics": 1, "min_score": 0.001, "min_margin": 0.001, "confirm_windows": 1},
            {"sample_rate_hz": 2048, "channels": [str(i) * 32 for i in range(8)],
             "frequencies_hz": [5, 45], "window_s": 4, "step_s": 1,
             "harmonics": 3, "min_score": 1, "min_margin": 1, "confirm_windows": 5},
            {"window_s": 1, "step_s": 1},
            {"sample_rate_hz": 100, "window_s": 1.1, "step_s": 0.29},
        ):
            with self.subTest(options=options):
                config = normalize(options)
                self.assertEqual({key: config[key] for key in options}, options)

    def test_scalar_ranges_and_strict_numeric_types(self):
        invalid = {
            "sample_rate_hz": (99, 2049, 250.0),
            "window_s": (0.99, 4.01),
            "step_s": (0.09, 1.01),
            "harmonics": (0, 4, 2.0),
            "min_score": (0, -1, 1.01),
            "min_margin": (0, -1, 1.01),
            "confirm_windows": (0, 6, 2.0),
        }
        for key, outside in invalid.items():
            for value in (*outside, True, False, None, "1", [], {}, math.nan, math.inf, -math.inf, 10**500):
                with self.subTest(key=key, value=value), self.assertRaisesRegex(ValueError, key):
                    normalize({key: value})

    def test_rejects_fractional_sample_counts(self):
        for key, value in (("window_s", 1.001), ("step_s", 0.125),
                           ("window_s", 1.0000000000001), ("step_s", 0.5000000000001)):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, key + ".*采样"):
                normalize({key: value})
        with self.assertRaisesRegex(ValueError, "step_s"):
            normalize({"sample_rate_hz": 251})

    def test_channel_names_are_exact_printable_labels(self):
        for labels in (None, "O1", ("O1",), [], list("abcdefghi"), ["O1", "O1"], [None], [[]],
                       [""], [" "], [" O1"], ["O1 "], ["O\t1"], ["O1\n"], ["O\u200b1"],
                       ["\udfff"], ["O" * 33]):
            with self.subTest(labels=labels), self.assertRaisesRegex(ValueError, "channels"):
                normalize({"channels": labels})

    def test_frequency_list_shape_and_values(self):
        for values in (None, 8, "8,10", (8, 10), [], [8], [5, 6, 7, 8, 9, 10, 11], [8, 8],
                       [4.99, 10], [10, 45.01], [8, True], [8, []], [8, "10"], [8, None],
                       [8, math.inf], [8, -math.inf], [8, math.nan], [8, 10**500]):
            with self.subTest(values=values), self.assertRaisesRegex(ValueError, "frequencies_hz"):
                normalize({"frequencies_hz": values})

    def test_resolution_and_harmonic_separation_include_exact_boundary(self):
        for frequencies, window in (([8, 8.5], 2), ([8, 8.25], 4), ([15.5, 8], 2)):
            config = normalize({"frequencies_hz": frequencies, "window_s": window})
            self.assertEqual(config["frequencies_hz"], frequencies)
        # 12.8 * 3 and 38.9 are exactly 0.5 Hz apart in the input decimals.
        edge = normalize({"frequencies_hz": [12.8, 38.9], "harmonics": 3})
        self.assertEqual(edge["frequencies_hz"], [12.8, 38.9])
        for frequencies, harmonics in (([8, 8.49], 1), ([8, 8.4999999999999], 1),
                                       ([8, 16], 2), ([15.51, 8], 2), ([8, 12], 3)):
            with self.subTest(frequencies=frequencies), self.assertRaisesRegex(ValueError, "1/window_s"):
                normalize({"frequencies_hz": frequencies, "harmonics": harmonics})
        with self.assertRaisesRegex(ValueError, "1/window_s"):
            normalize({"frequencies_hz": [8, 8.5], "window_s": 1})

    def test_nyquist_is_strict_for_every_harmonic(self):
        for frequency in (25, 26):
            with self.subTest(frequency=frequency), self.assertRaisesRegex(ValueError, "sample_rate_hz"):
                normalize({"sample_rate_hz": 100, "frequencies_hz": [8, frequency]})
        config = normalize({"sample_rate_hz": 100, "frequencies_hz": [8, 24.9]})
        self.assertEqual(config["frequencies_hz"], [8, 24.9])

    def test_command_count_characters_reserved_names_and_adapter(self):
        for names in (None, "ab", ("a", "b"), [], ["a"], ["a", "b", "c"], ["a", "a"], ["", "b"],
                      ["Left", "b"], ["_x", "b"], ["1go", "b"], ["a\n", "b"], ["左", "右"],
                      ["a" * 25, "b"], [[], "b"], ["neutral", "b"], ["idle", "b"], ["idles", "b"]):
            with self.subTest(names=names), self.assertRaisesRegex(ValueError, "commands"):
                normalize({"frequencies_hz": [8, 10], "commands": names, "adapter": "console"})
        for adapter in (None, "GRID", "custom", 1, [], {}):
            with self.subTest(adapter=adapter), self.assertRaisesRegex(ValueError, "adapter"):
                normalize({"adapter": adapter})

    def test_config_must_be_an_object_with_known_fields(self):
        for options in (None, [], "{}", False, {1: 2}, {"Channels": []}, {"source_id": "test-stream"}):
            with self.subTest(options=options), self.assertRaises(ValueError) as caught:
                normalize(options)
            self.assertNotIn("test-stream", str(caught.exception))

    def test_editor_bom_is_accepted_only_once_at_the_start(self):
        text = '{\r\n  "channels": ["枕区", "O2"]\r\n}'
        self.assertEqual(load_config("\ufeff" + text), load_config(text))
        for prefix in ("\ufeff\ufeff", " \ufeff", "\n\ufeff"):
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                load_config(prefix + text)
        with self.assertRaisesRegex(ValueError, "重复"):
            load_config('\ufeff{"step_s":0.1,"step_s":0.2}')

    def test_strict_json_no_duplicate_names_or_nonfinite_numbers(self):
        for text in ('{"step_s":0.1,"step_s":0.2}', r'{"step_s":0.1,"\u0073tep_s":0.2}',
                     '{"channels":[{"x":1,"x":2}]}'):
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, "重复"):
                load_config(text)
        for number in ("NaN", "Infinity", "-Infinity", "1e500", "-1e500"):
            with self.subTest(number=number), self.assertRaises(ValueError):
                load_config('{"min_score":' + number + '}')
        for text in (None, b"{}", "", "null", "[]", '{"window_s":"2"}', "[" * 2000 + "]" * 2000):
            with self.subTest(text=text), self.assertRaises(ValueError):
                load_config(text)
        with self.assertRaisesRegex(ValueError, "整数"):
            load_config('{"sample_rate_hz":' + "9" * 5000 + "}")
        # Depending on Python, a trailing comma is located at the comma
        # or at the following brace. Preserve the parser's actual coordinates.
        broken = '{"min_score":0.5,\n}'
        with self.assertRaises(json.JSONDecodeError) as parse:
            json.loads(broken)
        error = parse.exception
        with self.assertRaisesRegex(ValueError, f"第 {error.lineno} 行第 {error.colno} 列"):
            load_config(broken)
