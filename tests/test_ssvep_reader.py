# SPDX-License-Identifier: Apache-2.0
"""Exercise the reader with confirmed events and the offline synthetic pipeline."""

from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
READER = ROOT / "examples" / "reader"
sys.path.insert(0, str(ROOT))

from examples.reader.controls import Control, PAGES
from ssvep.settings import load_config, normalize
from ssvep_projects import _CORE, _fingerprint


def visible_pages(text):
    return [int(page) for page in re.findall(r"《雨夜书店》\s+第 (\d+) 页", text)]


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.text = (READER / "config.json").read_text(encoding="utf-8")
        self.config = load_config(self.text)

    def launch(self, cwd, script, *args):
        result = subprocess.run(
            [sys.executable, "-I", "-B", "-S", str(script), *args],
            cwd=cwd, capture_output=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        return result.stdout

    def generate(self, temp, *args):
        output = Path(temp).resolve() / "离线 读卡"
        self.launch(temp, ROOT / "create_ssvep.py", "my-reader", *args, "--output-root", str(output))
        project = output / "my-reader"
        # The released 0.3.2 host checks every runtime file, including the three CLIs.
        core = {name: (project / name).read_bytes() for name in _CORE}
        self.assertEqual(_fingerprint(core), "d07341cf84671f6bc7ae585fdf4d41723dd3a3c0d3ff3ba6cd3513ee0f1964d4")
        return project

    def test_example_is_a_full_two_target_configuration(self):
        self.assertEqual(json.loads(self.text), self.config)
        self.assertEqual(self.config["adapter"], "console")
        self.assertEqual(self.config["frequencies_hz"], [10, 12])
        self.assertEqual(self.config["commands"], ["previous", "next"])
        with self.assertRaisesRegex(ValueError, "config.json"):
            Control(normalize({}))
        with self.assertRaisesRegex(ValueError, "config.json"):
            Control({**self.config, "commands": ["next", "previous"]})

    def test_endpoints_never_wrap_and_held_commands_never_skip_a_page(self):
        with redirect_stdout(StringIO()) as output:
            book = Control(self.config)
            book.on_command("previous")
            book.on_neutral()
            book.on_command("previous")
            self.assertEqual(book.page, 1)
            book.on_neutral()
            book.on_command("next")
            book.on_command("next")
            self.assertEqual(book.page, 2)
            book.on_neutral()
            book.on_command("next")
            book.on_neutral()
            book.on_command("next")
            self.assertEqual(book.page, len(PAGES))
        text = output.getvalue()
        self.assertEqual(visible_pages(text), [2, 1, 2, 3])
        for title, body in PAGES:
            self.assertIn(title, text)
            self.assertIn(body, text)
        self.assertIn("上一页（不可用）", text)
        self.assertIn("下一页（不可用）", text)
        self.assertEqual(text.count("已到第一页"), 1)
        self.assertEqual(text.count("已到最后一页"), 1)

    def test_neutral_is_quiet_until_a_new_selection_and_close_is_final(self):
        with redirect_stdout(StringIO()) as output:
            book = Control(self.config)
            book.on_command("previous")
            for _ in range(5):
                book.on_neutral()
            self.assertEqual(book.page, 1)
            with self.assertRaises(ValueError):
                book.on_command("unknown")
            book.close()
            book.close()
            book.on_command("next")
            book.on_neutral()
        self.assertEqual(book.page, 1)
        self.assertEqual(output.getvalue().count("待机，停在第 1 页"), 1)
        self.assertEqual(visible_pages(output.getvalue()), [2, 1])

    def test_existing_project_can_be_converted_with_only_settings_and_controls(self):
        for args in ((), ("--config", str(READER / "config.json"))):
            with self.subTest(args=args), tempfile.TemporaryDirectory() as temp:
                project = self.generate(temp, *args)
                if not args:
                    shutil.copyfile(READER / "config.json", project / "config.json")
                shutil.copyfile(READER / "controls.py", project / "controls.py")
                self.assertIn("previous → next", self.launch(temp, project / "selftest.py"))
                self.assertEqual(visible_pages(self.launch(temp, project / "main.py")), [2, 1, 2])

    def test_reader_preset_runs_all_synthetic_scenarios_outside_the_project(self):
        with tempfile.TemporaryDirectory() as temp:
            project = self.generate(temp, "--preset", "reader")
            self.assertEqual(load_config((project / "config.json").read_text(encoding="utf-8")), self.config)
            self.assertEqual((project / "controls.py").read_text(encoding="utf-8"),
                             (READER / "controls.py").read_text(encoding="utf-8"))
            for scenario in ("sequence", "idle", "ambiguous", "dropout"):
                with self.subTest(scenario=scenario):
                    args = [] if scenario == "sequence" else ["--scenario", scenario]
                    text = self.launch(temp, project / "main.py", *args)
                    self.assertIn("合成演示", text)
                    active = scenario in ("sequence", "dropout")
                    self.assertEqual(visible_pages(text), [2, 1, 2] if active else [2])
                    self.assertEqual("previous → next" in text, active)
                    if scenario == "dropout":
                        self.assertIn("待机，停在第 1 页", text)
