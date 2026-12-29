# SPDX-License-Identifier: Apache-2.0
"""Keep CLI recovery examples specific, without printing submitted arguments."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server


class ReportHelpTests(unittest.TestCase):
    def error_line(self, *args):
        out, err = StringIO(), StringIO()
        out.reconfigure = lambda **kwargs: None
        with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as caught:
            server.main(args)
        self.assertEqual(caught.exception.code, 2)
        self.assertEqual(out.getvalue(), "")
        self.assertNotIn("private", err.getvalue())
        return err.getvalue().splitlines()[-1]

    def test_missing_or_invalid_format_shows_a_runnable_example(self):
        for args in (("--check", "--report"), ("--report", "--check"),
                     ("--check", "--report", "txt"), ("--check", "--report=private path")):
            with self.subTest(args=args):
                hint = self.error_line(*args)
                self.assertIn("python server.py --check --report text", hint)
                self.assertIn("--check --report json", hint)
                self.assertNotIn("--output-root", hint)

    def test_other_errors_keep_their_own_guidance(self):
        self.assertIn("--report requires --check", self.error_line("--report", "json"))
        self.assertIn("Omit --output-root", self.error_line("--check", "--output-root", "private"))
        for args in (("--print-config", "private"), ("--check", "--report", "text", "--private")):
            self.assertIn("Check the options", self.error_line(*args))
