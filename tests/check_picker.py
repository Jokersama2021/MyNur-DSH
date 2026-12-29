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

    def scan_button(self):
        return next(w for w in self.picker.frame.winfo_children()
                    if isinstance(w, connect_ui.ttk.Button) and w.cget("text") == "查找 LSL 来源")

    def test_offline_welcome_and_retry_at_minimum_width(self):
        picker = self.picker
        game = picker.game.path
        folder = game.parent
        lab = folder / "MyNur-Lab-demo.html"
        lab.write_bytes(b"not a game")
        width, height = self.root.minsize()

        def labels(widget):
            for child in widget.winfo_children():
                if isinstance(child, tk.Label):
                    yield child
                yield from labels(child)

        def visible(text):
            label = next(w for w in labels(picker.frame) if text in w.cget("text"))
            self.assertTrue(label.winfo_ismapped(), text)
            self.assertGreaterEqual(label.winfo_width(), label.winfo_reqwidth(), text)
            top = label.winfo_rooty() - picker.view.winfo_rooty()
            self.assertGreaterEqual(top, 0, text)
            self.assertLessEqual(top + label.winfo_reqheight(), picker.view.winfo_height(), text)

        with patch.object(connect_ui, "__file__", str(folder / "connect_ui.py")), \
                patch.object(connect_ui, "discover") as discover, \
                patch.object(connect_ui.webbrowser, "open") as opened, \
                patch.object(connect_ui.filedialog, "askopenfilename", side_effect=[str(lab), str(game)]):
            self.root.geometry(f"{width}x{max(400, self.root.winfo_pixels('2.08i'))}")
            self.root.focus_force()
            picker.select()
            self.root.update()
            for text in ("选择游戏文件", "离线核对", "不连接设备", "工坊", "HTML", "index.html"):
                with self.subTest(text=text):
                    visible(text)
            self.root.geometry(f"{width}x{height}")
            self.root.update()
            for text in ("选择游戏文件", "离线核对", "不连接设备"):
                visible(text)
            for button in (picker.go, picker.back):
                self.assertTrue(button.winfo_ismapped())
                self.assertGreaterEqual(button.winfo_width(), button.winfo_reqwidth())
                self.assertGreaterEqual(button.winfo_rooty(), picker.view.winfo_rooty() + picker.view.winfo_height())
            self.assertIs(self.root.focus_get(), picker.go)
            for _ in range(6):
                if picker.view.yview()[1] == 1:
                    break
                picker.go.event_generate("<Next>")
                self.root.update()
            visible("下载作品")
            for target in (picker.back, picker.go):
                self.root.focus_get().event_generate("<Tab>")
                self.root.update()
                self.assertIs(self.root.focus_get(), target)
            picker.go.event_generate("<Return>")
            self.root.update()
            self.assertIsNone(picker.game)
            self.assertIs(self.root.focus_get(), picker.go)
            self.assertEqual(picker.view.yview()[0], 0)
            with self.subTest(state="retry"):
                visible("下载作品")
            picker.go.event_generate("<Return>")
            self.root.update()
            self.assertEqual(picker.game.path, game)
            picker.select()
            self.root.update()
            visible("离线核对")
            discover.assert_not_called()
            opened.assert_not_called()


    def test_tab_past_optional_search_restores_reading_position_unless_scrolled(self):
        picker = self.picker
        scan = self.scan_button()
        self.root.geometry("%dx%d" % self.root.minsize())
        picker.back.focus_force()
        self.root.update()
        picker.view.yview_moveto(.12)
        self.root.update()
        original = picker.view.yview()
        picker.back.event_generate("<Tab>")
        self.root.update()
        self.assertIs(self.root.focus_get(), scan)
        self.assertGreater(picker.view.yview()[0], original[0])
        scan.event_generate("<Tab>")
        self.root.update()
        self.assertIs(self.root.focus_get(), picker.go)
        self.assertEqual(picker.view.yview(), original)

        scan.focus_set()
        self.root.update()
        scan.event_generate("<Prior>")
        self.root.update()
        manual = picker.view.yview()
        self.assertNotEqual(manual, original)
        picker.back.focus_set()
        self.root.update()
        self.assertEqual(picker.view.yview(), manual)

    def test_page_down_hint_reuses_the_header_only_for_hidden_game_details(self):
        picker = self.picker
        path = picker.game.path.with_name("课堂文件" * 14 + " (2).html")
        path.write_bytes(picker.game.page)
        picker.select(path)
        width, height = self.root.minsize()
        self.root.geometry(f"{width}x{height}")
        self.root.update()
        self.assertIn("Page Down", picker.header.cget("text"))
        line = picker.header.winfo_reqheight()
        picker.select(path)
        self.root.update()
        self.assertIn("Page Down", picker.header.cget("text"))
        self.root.geometry(f"{width}x{self.root.winfo_pixels('4i')}")
        self.root.update()
        self.assertNotIn("Page Down", picker.header.cget("text"))
        self.assertEqual(picker.header.winfo_reqheight(), line)
        self.root.geometry(f"{width}x{height}")
        picker.select()
        self.root.update()
        self.assertNotIn("Page Down", picker.header.cget("text"))

    def test_short_review_shows_settings_and_mixed_result_then_restores_file_identity(self):
        picker = self.picker
        title = "课堂夜航练习" * 5
        path = picker.game.path.with_name("同名下载" * 10 + " (2).html")
        path.write_bytes(projects._render("sprint", "racer", projects._config("racer", {
            "title": title, "threshold": .83, "goal": 6, "palette": "sunset",
        })))
        picker.select(path)
        width, _ = self.root.minsize()
        self.root.geometry(f"{width}x{self.root.winfo_pixels('2.6i')}")
        self.root.update()

        def visible(widget):
            self.assertTrue(widget.winfo_ismapped())
            top = widget.winfo_rooty() - picker.view.winfo_rooty()
            self.assertGreaterEqual(top, 0)
            self.assertLessEqual(top + widget.winfo_reqheight(), picker.view.winfo_height())
            self.assertGreaterEqual(widget.winfo_width(), widget.winfo_reqwidth())

        labels = [w for w in picker.frame.winfo_children() if isinstance(w, tk.Label)]
        for value in ("83%", "6 星", "晚霞"):
            visible(next(w for w in labels if value in w.cget("text")))
        board = next(w for w in picker.frame.winfo_children() if w.grid_slaves())
        mixed = board.winfo_children()[0].winfo_children()
        self.assertEqual(mixed[1].cget("text"), dict(picker.game.forecast)["综合"])
        for label in mixed:
            visible(label)
        self.assertIn("Page Down", picker.header.cget("text"))

        self.root.geometry(f"{self.root.winfo_pixels('5i')}x{self.root.winfo_pixels('4.5i')}")
        self.root.update()
        heading = next(w for w in labels if w.cget("text") == title)
        visible(heading)
        visible(picker.filename)
        self.assertIn(path.name, picker.filename.cget("text").replace("\n", ""))
        self.assertLess(picker.filename.winfo_rooty(), board.winfo_rooty())
        self.assertNotIn("Page Down", picker.header.cget("text"))

    def test_short_review_distinguishes_same_title_and_rules_with_a_long_project_id(self):
        picker = self.picker
        path = picker.game.path.with_name("同名.html")
        width, _ = self.root.minsize()
        self.root.geometry(f"{width}x{self.root.winfo_pixels('2.6i')}")
        for template, palette, theme in (("racer", "aurora", "极光"), ("racer", "sunset", "晚霞"),
                                         ("lighthouse", "sunset", "晚霞")):
            path.write_bytes(projects._render("workshop-summer-school-simulation-team-1", template,
                projects._config(template, {"title": "同名作品", "threshold": .8400000000000001,
                                            "goal": 6, "palette": palette})))
            picker.select(path)
            self.root.update()
            board = next(w for w in picker.frame.winfo_children() if w.grid_slaves())
            mixed = board.winfo_children()[0]
            top = picker.view.winfo_rooty()
            self.assertLessEqual(mixed.winfo_rooty() + mixed.winfo_reqheight(), top + picker.view.winfo_height())
            visible = " ".join(w.cget("text") for w in picker.frame.winfo_children()
                               if isinstance(w, tk.Label) and top <= w.winfo_rooty()
                               and w.winfo_rooty() + w.winfo_reqheight() <= mixed.winfo_rooty())
            for text in (projects.TITLES[template], theme, "84.00000000000001%", "6 星", "合成"):
                self.assertIn(text, visible)

    def test_wrapped_filename_preserves_the_extension_and_keeps_the_actions_clear(self):
        picker = self.picker
        path = picker.game.path.with_name("SpringStudyExperimental" * 3 + ".HTML")
        path.write_bytes(picker.game.page)
        picker.select(path)
        for width in ("3.3i", "4.2i", "5i"):
            self.root.geometry(f"{self.root.winfo_pixels(width)}x300")
            self.root.update()
            label = picker.filename
            text = label.cget("text")
            self.assertEqual(text.replace("\n", ""), "所选文件  " + path.name)
            height = label.winfo_reqheight()
            label.configure(text=text[:-4])
            self.assertEqual(label.winfo_reqheight(), height)
            label.configure(text=text)
            self.assertLessEqual(picker.view.winfo_rooty() + picker.view.winfo_height(),
                                 picker.go.winfo_rooty())

    def test_review_keeps_the_mixed_result_first_and_actions_visible_when_resized(self):
        picker = self.picker
        self.check_forecast(["混合信号", "稳定信号", "质量不佳", "信号中断"])
        path = picker.game.path.with_name("Racer 飞车.html")
        path.write_bytes(projects._render("racer", "lighthouse", projects._config("lighthouse", {
            "title": "逐光飞车 · Race", "threshold": .85, "goal": 5,
        })))
        picker.select(path)
        self.root.update()
        self.check_forecast(["综合演示", "稳定信号", "质量较差", "中途断流"])

    def check_forecast(self, names):
        picker = self.picker
        board = next(w for w in picker.frame.winfo_children() if w.grid_slaves())
        cells = board.winfo_children()
        for width in ("3.3i", "5i"):
            self.root.geometry(f"{self.root.winfo_pixels(width)}x300")
            self.root.update()
            shown = [tuple(w.cget("text") for w in c.winfo_children()) for c in cells]
            self.assertEqual([name for name, _ in shown], names)
            original = dict(picker.game.forecast)
            self.assertEqual([outcome for _, outcome in shown],
                             [original[key] for key in ("综合", "稳定", "质量异常", "断流")])
            for cell in cells[1:]:
                self.assertGreaterEqual(cell.winfo_y(), cells[0].winfo_height())
            for widget in [picker.go, picker.back, *(w for c in cells for w in c.winfo_children())]:
                self.assertEqual(widget.winfo_width(), widget.winfo_reqwidth())
            self.assertIs(self.root.focus_lastfor(), picker.go)

    def test_failed_replacement_preserves_the_game_and_focuses_the_file_button(self):
        picker = self.picker
        width, height = (self.root.winfo_pixels(size) for size in ("3.9i", "2.7i"))
        self.root.geometry(f"{width}x{height}")
        original = picker.game
        wrong = original.path.parent / "Lab.html"
        wrong.write_bytes(b"not a game")
        with patch.object(connect_ui.filedialog, "askopenfilename", side_effect=[str(wrong), ""]), \
                patch.object(connect_ui, "discover") as discover:
            picker.browse()
            self.root.update()
            self.assertIs(picker.game, original)
            self.assertIs(self.root.focus_lastfor(), picker.back)
            notice = next(w for w in picker.frame.winfo_children()
                          if isinstance(w, tk.Label) and "未更换作品" in w.cget("text"))
            self.assertLessEqual(notice.winfo_y() + notice.winfo_height(),
                                 picker.view.canvasy(0) + picker.view.winfo_height())
            picker.browse()
            self.assertIs(picker.game, original)
            discover.assert_not_called()

    def test_transient_launch_error_retains_choices_but_moved_file_requires_reselection(self):
        picker = self.picker
        original = picker.game
        picker.choose([dict(name="MyNur", source_id="first", rate_hz=500, channels=["CH1", "CH2"])])
        self.choose(picker.source, 0)
        self.choose(picker.channel, 1)
        with patch.object(connect, "GameServer", side_effect=OSError("private-marker")), \
                patch.object(connect_ui.webbrowser, "open") as browser:
            picker.go.invoke()
            self.assertIs(picker.game, original)
            self.assertEqual((picker.source.current(), picker.channel.current()), (0, 1))
            self.assertNotIn("private-marker", picker.message.cget("text"))
            self.assertIn("重试", picker.go.cget("text"))
            self.choose(picker.channel, 0)
            self.assertEqual(picker.go.cget("text"), "打开游戏")
            browser.assert_not_called()
        original.path.rename(original.path.with_name("moved.html"))
        with patch.object(connect.GameServer, "server_bind") as bind:
            picker.go.invoke()
            self.assertIsNone(picker.game)
            bind.assert_not_called()

    def test_short_window_keeps_actions_visible_and_scrolling_does_not_select_a_source(self):
        picker = self.picker
        self.root.geometry("380x300")
        self.root.update()
        for button in (picker.go, picker.back):
            self.assertTrue(button.winfo_ismapped())
            self.assertEqual(button.winfo_height(), button.winfo_reqheight())
            self.assertLessEqual(button.winfo_rooty() + button.winfo_height(),
                                 self.root.winfo_rooty() + self.root.winfo_height())
        self.assertLess(picker.view.yview()[1], 1)
        picker.review(connect.NO_SOURCES, retry=True)
        self.root.update()
        self.assertIs(self.root.focus_lastfor(), picker.go)
        self.assertTrue(picker.go.winfo_ismapped())
        self.assertEqual(picker.go.winfo_height(), picker.go.winfo_reqheight())
        self.assertLessEqual(picker.go.winfo_rooty() + picker.go.winfo_height(),
                             self.root.winfo_rooty() + self.root.winfo_height())
        picker.choose([dict(name="MyNur", source_id="first", rate_hz=500, channels=["CH1"])])
        self.root.update()
        picker.source.event_generate("<MouseWheel>", delta=-120)
        self.root.update()
        self.assertEqual(picker.source.current(), -1)
        self.assertTrue(picker.go.instate(["disabled"]))

    def test_channel_field_distinguishes_unavailable_available_and_focused(self):
        picker = self.picker
        picker.choose([dict(name="Demo", source_id="first", rate_hz=500, channels=["CH1"])])
        picker.source.focus_force()
        self.root.update()
        box = picker.channel
        style = connect_ui.ttk.Style(self.root)

        def color(option):
            name = box.cget("style") or box.winfo_class()
            value = style.lookup(name, option, box.state())
            self.assertTrue(value, (name, option, box.state()))
            return box.winfo_rgb(value)

        self.assertTrue(box.instate(["disabled"]))
        unavailable = color("fieldbackground")
        self.choose(picker.source, 0)
        self.assertTrue(box.instate(["readonly", "!disabled", "!focus"]))
        self.assertNotEqual(color("fieldbackground"), unavailable)
        border = color("bordercolor")
        box.focus_set()
        self.root.update()
        self.assertTrue(box.instate(["focus"]))
        self.assertNotEqual(color("bordercolor"), border)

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

    def test_x11_wheel_scrolls_the_page_without_switching_source_or_channel(self):
        if self.root.tk.call("tk", "windowingsystem") != "x11":
            self.skipTest("X11 sends wheel events as buttons 4 and 5")
        self.root.geometry("400x260")
        picker = self.picker
        picker.choose([dict(name="MyNur", source_id=k, rate_hz=500, channels=["CH1", "CH2", "CH3"])
                       for k in ("first", "second", "third")])
        self.root.update()
        self.choose(picker.source, 1)
        self.choose(picker.channel, 1)
        for widget in (picker.source, picker.channel, picker.frame):
            for button, direction in ((4, -1), (5, 1)):
                with self.subTest(widget=widget, button=button):
                    picker.view.yview_moveto(.22)
                    self.root.update()
                    start = picker.view.yview()[0]
                    widget.event_generate(f"<Button-{button}>", x=2, y=2)
                    self.root.update()
                    self.assertEqual((picker.source.current(), picker.channel.current()), (1, 1))
                    self.assertGreater((picker.view.yview()[0] - start) * direction, 0)

    def test_no_sources_and_lookup_error_offer_explicit_retry_without_connecting(self):
        picker = self.picker
        original = picker.game
        self.root.geometry("410x340")
        with patch.object(connect_ui, "Thread") as worker, patch.object(self.root, "after") as schedule, \
                patch.object(connect, "list_sources", side_effect=[[], ImportError()]) as lookup, \
                patch.object(connect.Game, "open") as launch:
            for attempt, notice in enumerate((connect.NO_SOURCES, connect.NO_LSL), start=1):
                button = self.scan_button() if attempt == 1 else picker.go
                button.invoke()
                self.assertEqual(picker.go.cget("text"), "取消")
                worker.call_args.kwargs["target"]()
                schedule.call_args.args[1]()
                self.root.update()
                self.assertEqual(worker.call_count, attempt)
                self.assertEqual(lookup.call_count, attempt)
                self.assertEqual(picker.go.cget("text"), "重新查找")
                self.assertEqual(picker.back.cget("text"), "返回核对")
                self.assertTrue(any(isinstance(w, tk.Label) and w.cget("text") == notice
                                    for w in picker.frame.winfo_children()))
            picker.back.invoke()
            self.assertIs(picker.game, original)
            self.assertEqual(picker.go.cget("text"), "完成并关闭")
            self.assertEqual(worker.call_count, 2)
            launch.assert_not_called()

    def test_held_enter_does_not_also_cancel_search(self):
        picker = self.picker
        with patch.object(connect_ui, "Thread") as worker, patch.object(self.root, "after"):
            self.scan_button().focus_force()
            self.root.update()
            for _ in range(2):
                self.root.focus_get().event_generate("<KeyPress-Return>")
                self.root.update()
                self.assertEqual(picker.go.cget("text"), "取消")
                self.assertIs(self.root.focus_get(), picker.go)
            picker.go.event_generate("<KeyRelease-Return>")
            picker.go.event_generate("<KeyPress-Return>")
            self.root.update()
            self.assertEqual(picker.go.cget("text"), "完成并关闭")
            worker.return_value.start.assert_called_once_with()

    def test_enter_on_optional_search_then_escape_keeps_the_game(self):
        picker = self.picker
        original = picker.game
        self.assertEqual(picker.go.cget("text"), "完成并关闭")
        self.assertIs(self.root.focus_lastfor(), picker.go)
        scan = self.scan_button()
        with patch.object(connect_ui, "Thread") as worker, patch.object(connect_ui, "discover") as discover, \
                patch.object(self.root, "after"):
            # A fresh test window may not have received keyboard focus from the WM.
            scan.focus_force()
            self.root.update()
            scan.event_generate("<Return>")
            self.root.update()
            worker.return_value.start.assert_called_once_with()
            self.assertEqual(picker.go.cget("text"), "取消")
            picker.go.focus_force()
            self.root.update()
            picker.go.event_generate("<Escape>")
            self.root.update()
            self.assertIs(picker.game, original)
            self.assertEqual(picker.go.cget("text"), "完成并关闭")
            self.assertIs(self.root.focus_lastfor(), picker.go)
            discover.assert_not_called()


if __name__ == "__main__":
    unittest.main()
