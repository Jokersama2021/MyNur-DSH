# SPDX-License-Identifier: Apache-2.0
"""Optional GUI regression tests. Run with a display: python -IBS tests/check_picker.py."""

from contextlib import contextmanager
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import connect
import connect_ui
import projects


class PickerTest(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        path = Path(work.name).resolve()
        projects.run_tool(path, "create_project", {"template_id": "racer", "project_id": "sprint"})
        self.root = tk.Tk()
        self.picker = connect_ui.Picker(self.root)
        self.addCleanup(self.picker.close)
        self.picker.select(path / "sprint" / "index.html")
        self.root.update()

    def choose(self, box, index):
        box.current(index)
        box.event_generate("<<ComboboxSelected>>")
        self.root.update()

    def test_same_name_new_id_requires_fresh_channel_and_stops_on_return(self):
        calls = []

        @contextmanager
        def fake_game(source, channel):
            calls.append((source["source_id"], channel))
            try:
                yield "about:blank"
            finally:
                calls.append("closed")

        picker = self.picker
        sources = [dict(name="MyNur", source_id=k, rate_hz=500, channels=["CH1", "CH2"])
                   for k in ("first", "second")]
        with patch.object(connect.Game, "open", side_effect=fake_game), \
                patch.object(connect_ui.webbrowser, "open") as opened:
            picker.choose(sources)
            self.root.update()
            self.assertTrue(picker.go.instate(["disabled"]))
            self.choose(picker.source, 0)
            self.choose(picker.channel, 1)
            self.assertFalse(picker.go.instate(["disabled"]))
            self.choose(picker.source, 1)
            self.assertEqual(picker.channel.current(), -1)
            self.assertTrue(picker.go.instate(["disabled"]))
            picker.go.invoke()
            self.assertEqual(calls, [])
            self.choose(picker.channel, 0)
            picker.go.invoke()
            self.assertEqual(calls, [("second", "CH1")])
            opened.assert_called_once_with("about:blank")
            picker.go.invoke()
            self.assertEqual(calls, [("second", "CH1"), "closed"])
            self.assertIsNotNone(picker.game)

    def test_cancel_discards_pending_discovery(self):
        callbacks = []
        picker = self.picker
        with patch.object(connect_ui, "Thread") as worker, \
                patch.object(connect_ui, "discover", return_value=[]), \
                patch.object(self.root, "after", side_effect=lambda ms, f: callbacks.append(f)), \
                patch.object(picker, "choose") as show_sources:
            picker.scan()
            picker.go.invoke()
            worker.call_args.kwargs["target"]()
            callbacks[0]()
            show_sources.assert_not_called()
            self.assertEqual(len(callbacks), 1)
            self.assertIsNotNone(picker.game)


if __name__ == "__main__":
    unittest.main()
