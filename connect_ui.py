# SPDX-License-Identifier: Apache-2.0
"""Optional local picker. Tk is imported only when an operator asks for a window."""

from contextlib import ExitStack
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Thread
import tkinter as tk
from tkinter import filedialog, font, ttk
import webbrowser

from connect import (
    InvalidGame, Notice, PALETTE_LABELS, PRECAUTIONS, SCENES, describe, discover, inspect_game,
)


PAPER, INK, TEAL = "#f8faf7", "#102e2b", "#145649"
CONTROL = "#72867e"
SUBTLE, HAIRLINE, WARNING = "#49645e", "#d5e1dc", "#9d3c20"


def _game_filename(path):
    """Show only the chosen file, never a parent path or injected line/bidi controls."""
    name = path.name if path.suffix.lower() == ".html" else "index.html"
    return "".join(ch if ch.isprintable() else "�" for ch in name)


def _review_summary(game):
    theme = PALETTE_LABELS.get(getattr(game, "palette", ""))
    return f"{game.summary} · {theme}" if theme else game.summary


def _review_forecast(game):
    """Match the workshop and game menus without changing the CLI report."""
    order = ("mixed", "steady", "poor_quality", "dropout")
    labels = {
        "lighthouse": ("综合演示", "稳定信号", "质量较差", "中途断流"),
        "racer": ("混合信号", "稳定信号", "质量不佳", "信号中断"),
    }.get(getattr(game, "template", ""))
    report = dict(game.forecast)
    for index, key in enumerate(order):
        name = SCENES[key]
        yield key, labels[index] if labels else name, report[name]


class Picker:
    def __init__(self, root):
        self.root = root
        self.game = None
        self.return_view = None
        self.coast = None
        self.filename = None
        self.details = None
        self.session = ExitStack()
        self.generation = 0
        root.title("MyNur Connect")
        root.configure(bg=PAPER)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.escape = self.close
        self.enter_down = False
        root.bind("<KeyRelease-Return>", self._release_enter)
        root.bind("<KeyRelease-KP_Enter>", self._release_enter)
        root.bind("<FocusOut>", self._release_enter)
        root.bind("<Escape>", lambda event: self.escape())
        default = font.nametofont("TkDefaultFont")
        families = set(font.families())
        family = next((f for f in ("Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC")
                       if f in families), default.cget("family"))
        self.body = (family, 11)
        self.emphasis = (family, 11, "bold")
        self.heading = (family, 19, "bold")
        self.small = (family, 10)
        self.width = min(int(root.winfo_fpixels("4.65i")), root.winfo_screenwidth() - 96)
        self.pad = max(16, int(root.winfo_fpixels("0.2i")))
        style = ttk.Style(root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("TButton", background=PAPER, foreground=TEAL, font=self.body,
                        bordercolor=CONTROL, lightcolor=PAPER, darkcolor=PAPER, padding=(12, 7))
        style.map("TButton", background=[("active", "#e4f0ea")], bordercolor=[("focus", TEAL)])
        style.configure("Go.TButton", font=self.emphasis, foreground="white", background=TEAL, bordercolor=TEAL,
                        lightcolor=TEAL, darkcolor=TEAL, focuscolor="white")
        style.configure("Optional.TButton", font=self.small, padding=(8, 4), foreground=SUBTLE)
        style.map("Go.TButton", background=[("disabled", "#cfdbd6"), ("active", "#0a4036")],
                  foreground=[("disabled", SUBTLE)])
        style.configure("TCombobox", padding=5, bordercolor=CONTROL, arrowsize=14)
        style.map("TCombobox", fieldbackground=[("disabled", "#cfdbd6"), ("readonly", "white")],
                  bordercolor=[("disabled", HAIRLINE), ("focus", INK)],
                  foreground=[("readonly", INK)], selectbackground=[("readonly", "white")],
                  selectforeground=[("readonly", INK)])
        root.option_add("*TCombobox*Listbox.font", self.body)
        # Keep the actions reachable even when the text is taller than the screen.
        self.bar = tk.Frame(root, bg="#e9f1ec", padx=self.pad, pady=2 * self.pad // 3)
        self.bar.pack(side="bottom", fill="x")
        self.view = tk.Canvas(root, bg=PAPER, highlightthickness=0, takefocus=False,
                              width=self.width + 2 * self.pad, height=1)
        self.view.pack(fill="both", expand=True, pady=(0, self.pad // 2))
        self.scroll = ttk.Scrollbar(root, command=self.view.yview, takefocus=False)
        self.view.configure(yscrollcommand=self._scroll)
        self.frame = tk.Frame(self.view, bg=PAPER, padx=self.pad)
        self.window = self.view.create_window(0, 0, window=self.frame, anchor="nw")
        self.view.bind("<Configure>", self._resize)
        self.frame.bind("<Configure>", self._content)
        root.bind("<FocusIn>", self._reveal)
        self._bind_wheel(root)
        for key, step in (("<Prior>", -1), ("<Next>", 1)):
            root.bind(key, lambda e, delta=step: self.view.yview_scroll(delta, "pages"))
        # Leave room for a wrapped error above the fixed actions on high-DPI displays.
        min_height = min(root.winfo_pixels("1.8i"), root.winfo_screenheight() - 100)
        root.minsize(min(root.winfo_pixels("3.3i"), root.winfo_screenwidth() - 32), max(200, min_height))

    def _scroll(self, first, last):
        if self.return_view and self.return_view[1] != (float(first), float(last)):
            self.return_view = None  # Manual scrolling or resizing supersedes Tab.
        if float(first) <= 0 and float(last) >= 1:
            self.scroll.pack_forget()
        elif not self.scroll.winfo_manager():
            self.scroll.pack(side="right", fill="y", before=self.view)
        self.scroll.set(first, last)

    def _review_hint(self, event):
        if self.details is not None:
            title, subtitle, board, caption = self.details
            # Measure the first outcome in the normal order. A long title or a
            # copied filename can use several lines, even on a tall display.
            below = self.compact
            needed = board.winfo_y() + board.winfo_children()[0].winfo_reqheight()
            if below:
                needed += title.winfo_reqheight() + self.filename.winfo_reqheight() + 6
                needed += caption.winfo_reqheight() + self.pad // 3
            hidden = needed > self.view.winfo_height()
            if hidden != below:
                self.compact = hidden
                if hidden:
                    caption.pack_configure(after=board)
                    title.pack_configure(after=caption, pady=(self.pad // 2, 0))
                else:
                    caption.pack_configure(before=board)
                    title.pack_configure(before=subtitle, pady=0)
                self.filename.pack_configure(after=title)
            # Keep the hint on the same line to avoid another reflow.
            text = "MyNur   /   离线核对完成"
            if hidden:
                text = "离线核对完成 · 合成试跑"
                hint = "离线核对完成 · 合成试跑 · Page Down"
                if self.root.tk.call("font", "measure", self.header.cget("font"), hint) <= self.width:
                    text = hint
            if self.header.cget("text") != text:
                self.header.configure(text=text)

    def _bind_wheel(self, widget):
        widget.bind("<MouseWheel>", self._wheel)
        if widget.tk.call("tk", "windowingsystem") == "x11":
            widget.bind("<Button-4>", self._wheel)
            widget.bind("<Button-5>", self._wheel)

    def _wheel(self, event):
        self.view.yview_scroll(-1 if event.num == 4 or event.delta > 0 else 1, "units")
        return "break"

    def _resize(self, event):
        self.view.itemconfigure(self.window, width=event.width)
        self.width = max(1, event.width - 2 * self.pad)
        for child in self.frame.winfo_children():
            if child is self.filename:
                self._wrap_filename()
            elif isinstance(child, tk.Label):
                child.configure(wraplength=max(1, self.width - 2 * int(child.cget("padx"))))
        if self.coast is not None:
            # Only use space left over after the native labels and fixed actions.
            text = self.frame.winfo_reqheight() - self.coast.master.winfo_reqheight()
            height = min(event.height - text - self.pad, event.width // 3, self.pad * 12)
            self.coast.configure(height=max(1, height))
        self._review_hint(event)

    def _wrap_filename(self):
        # Tk splits long, unspaced names anywhere. Keep the extension on one line.
        text = "所选文件  " + _game_filename(self.game.path)
        self.filename.configure(wraplength=self.width, text=text[:-4])
        dot_height = self.filename.winfo_reqheight()
        self.filename.configure(text=text)
        if self.filename.winfo_reqheight() > dot_height:
            self.filename.configure(text=text[:-5] + "\n" + text[-5:])

    def _content(self, event):
        limit = self.root.winfo_screenheight() - self.bar.winfo_reqheight() - self.pad // 2 - 100
        self.view.configure(scrollregion=(0, 0, event.width, event.height),
                            height=min(event.height, max(100, limit)))

    def _reveal(self, event):
        """Tab can land on an entry below the visible part of the page."""
        parent = getattr(event.widget, "master", None)
        if parent is self.bar and self.return_view:
            start, shown = self.return_view
            self.return_view = None
            if self.view.yview() == shown:
                self.view.yview_moveto(start)
        if parent is not self.frame:
            return
        top = event.widget.winfo_y()
        bottom = top + event.widget.winfo_height()
        y = self.view.canvasy(0)
        height = self.view.winfo_height()
        if top < y or bottom > y + height:
            start = self.view.yview()[0]
            self.view.yview_moveto((top if top < y else bottom - height) / self.frame.winfo_height())
            if event.widget is self.optional:
                self.return_view = start, self.view.yview()

    def _welcome(self):
        """The artwork stays decorative. Keep both lines as native text labels."""
        night = "#073641"
        band = tk.Frame(self.frame, bg=night)
        band.pack(fill="x", pady=(self.pad // 2, 0))
        left = tk.Frame(band, bg=night, padx=self.pad * 2 // 3, pady=self.pad // 2)
        left.pack(side="left")
        self.header = tk.Label(left, text="离线核对  ·  不连接设备", fg="#bceade",
                               font=(*self.small, "bold"), bg=night, padx=0)
        self.header.pack(anchor="w")
        tk.Label(left, text="选择游戏文件", fg="white", bg=night, font=self.heading,
                 padx=0).pack(anchor="w", pady=(3, 0))

        # The right edge may be clipped on a very narrow screen. The controls
        # and file selection instructions never depend on the illustration.
        coast = tk.Canvas(band, bg=night, width=1, height=1, takefocus=False,
                          highlightthickness=0, borderwidth=0)
        coast.pack(side="right", fill="both", expand=True)
        self.coast = coast
        coast.bind("<Configure>", self._draw_coast)

    @staticmethod
    def _draw_coast(event):
        canvas = event.widget
        canvas.delete("all")
        w, h = event.width, event.height
        if w < h * .7:
            return
        scale = min(w / 114, h / 82)
        x = w - 42 * scale
        y = h - 26 * scale

        def shape(color, *points):
            coords = [(x + a * scale, y + b * scale) for a, b in points]
            canvas.create_polygon(*coords, fill=color, outline="")

        shape("#0c5156", (-74, 14), (42, -60), (42, 26), (-52, 26))
        shape("#16706a", (-76, 26), (42, -41), (42, 26))
        shape("#428a80", (-105, 3), (0, -32), (11, -32), (11, -26), (-72, 14))
        shape("#a6caaa", (-66, -6), (7, -31), (7, -27), (-46, 1))
        shape("#0b444c", (-175, 26), (-68, 5), (-17, 10), (50, -3), (50, 28), (-175, 28))
        shape("#7fbaa9", (-72, 10), (-34, 10), (-50, 12))
        shape("#53958d", (-95, 17), (-57, 17), (-66, 19))
        shape("#f3ebcf", (-3, 5), (1, -23), (12, -23), (17, 5))
        shape("#ee7953", (-1, -8), (0, -16), (12, -19), (14, -11))
        shape("#fdbb6d", (-3, -33), (7, -41), (16, -33))
        shape("#ffdc86", (0, -34), (13, -34), (13, -24), (0, -24))
        shape("#fffbe0", (3, -32), (10, -32), (10, -26), (3, -26))
        shape("#172f39", (-3, -25), (16, -25), (16, -22), (-3, -22))
        shape("#0a2b35", (-32, 28), (-11, 4), (18, 2), (51, -8), (51, 28))
        for a, b in ((-52, -34), (-27, -44), (29, -29), (-92, -19), (-133, -39)):
            shape("#faf2cf", (a, b-3), (a+1, b-1), (a+3, b), (a+1, b+1),
                  (a, b+3), (a-1, b+1), (a-3, b), (a-1, b-1))

    def reset(self, step, escape=None, *, note="", welcome=False):
        self.optional = self.return_view = None
        self.coast = None
        self.filename = None
        self.details = None
        self.generation += 1
        self.escape = escape or self.close
        for parent in (self.frame, self.bar):
            for child in parent.winfo_children():
                child.destroy()
        self.view.yview_moveto(0)
        if welcome and not note:
            self._welcome()
            return
        if note:
            # A long title can push the reason for a failed action off-screen.
            warning = self.label(note, WARNING, face=self.small, space=self.pad // 2)
            warning.configure(bg="#fff0e2", padx=7, pady=5, wraplength=max(1, self.width - 14))
        else:
            self.header = self.label(f"MyNur   /   {step}", TEAL, face=(*self.small, "bold"), space=self.pad * 2 // 3)
        tk.Frame(self.frame, height=1, width=self.width, bg=HAIRLINE).pack(fill="x", pady=(8, 12))

    def label(self, text, color=INK, *, face=None, space=0):
        widget = tk.Label(self.frame, text=text, bg=PAPER, fg=color, font=face or self.body,
                          justify="left", anchor="w", wraplength=self.width, padx=0, pady=0, borderwidth=0)
        widget.pack(fill="x", pady=(space, 0))
        return widget

    def actions(self, primary, go, secondary=None, back=None):
        self.go = ttk.Button(self.bar, text=primary, command=go, style="Go.TButton")
        self.go.pack(side="right")
        if secondary:
            self.back = ttk.Button(self.bar, text=secondary, command=back)
            self.back.pack(side="left")
        for button in self.bar.winfo_children():
            button.bind("<Return>", self._activate)
            button.bind("<KP_Enter>", self._activate)
        self.go.focus_set()

    def _release_enter(self, event):
        if event.type != tk.EventType.FocusOut or self.root.focus_displayof() is None:
            self.enter_down = False

    def _activate(self, event):
        # A held Enter must not cancel a search or close the next page.
        if not self.enter_down:
            self.enter_down = True
            event.widget.invoke()
        return "break"

    def select(self, path=None, note=""):
        try:
            self.game = inspect_game(path) if path else None
        except Notice as exc:
            self._keep_selection(str(exc))
            return
        self.review(note)
        if self.game and note:
            self.back.focus_set()

    def _return_to_review(self):
        self.session.close()
        self._keep_selection(redraw=True)

    def _keep_selection(self, note="", *, redraw=False):
        """Keep a cancelled dialog in place, but rebuild after leaving another page."""
        if self.game:
            try:
                self.game.verify_page()
            except InvalidGame as previous:
                self.game = None
                note = "上次选择已失效。" + str(previous)
            except Notice as previous:
                note = "上次选择暂时无法核对。" + str(previous)
            else:
                if note:
                    note = "未更换作品。" + note
        if note or redraw:
            self.review(note)
            if self.game and note:
                self.back.focus_set()

    def review(self, note="", *, retry=False):
        if retry:
            # Keep the error and an explicit retry within reach on a small display.
            self.reset("02  核对信号", self._return_to_review, note=note)
            self.label("未连接设备", face=self.heading)
            self.label("检查后可重新查找来源，或返回离线核对。", SUBTLE, space=8)
            self.actions("重新查找", self.scan, "返回核对", self._return_to_review)
            return
        if not self.game:
            self.reset("01  选择作品", note=note, welcome=True)
            if note:
                self.label("重新选择游戏", face=self.heading)
            self.label("工坊导出的 HTML 或项目的 index.html", space=self.pad // 2)
            self.label("选好后用合成信号试跑 4 种场景。", SUBTLE, face=self.small, space=4)
            labs = [p for p in Path(__file__).parent.glob("MyNur-Lab-*.html")
                    if p.is_file() and not p.is_symlink()]
            if len(labs) == 1:
                self.label("只有 MyNur-Lab 文件？", TEAL, face=self.emphasis, space=self.pad)
                self.label("先在工坊里点「下载作品」，再回到这里选游戏。", SUBTLE, face=self.small, space=4)
                self.actions("选择游戏 HTML", self.browse, "打开作品工坊",
                             lambda: self.open_lab(labs[0]))
            else:
                self.label("还没有游戏？在工坊里点「下载作品」，再选下载的 HTML。", SUBTLE, face=self.small, space=self.pad)
                self.actions("选择游戏 HTML", self.browse)
            return
        self.reset("离线核对完成", note=note)
        title = self.label(self.game.title, face=self.heading)
        self.filename = self.label("所选文件  " + _game_filename(self.game.path), TEAL, space=6)
        self._wrap_filename()
        subtitle = self.label(_review_summary(self.game), SUBTLE, face=self.small, space=4)
        action = "36 秒合成试跑 · 双击游戏 HTML 试玩" if not note else "36 秒合成试跑 · 未连接设备"
        caption = self.label(action, TEAL, face=self.emphasis, space=self.pad // 3)
        board = tk.Frame(self.frame, bg=PAPER)
        board.pack(fill="x", pady=(6, 0))
        for key, name, outcome in _review_forecast(self.game):
            mixed = key == "mixed"
            cell = tk.Frame(board, bg=TEAL if mixed else "#e9f1ec", padx=10 if mixed else 4, pady=5)
            tk.Label(cell, text=name, fg="white" if mixed else TEAL, bg=cell["bg"],
                     font=self.body if mixed else self.small).pack(side="left" if mixed else "top")
            tk.Label(cell, text=outcome, fg="white" if mixed else INK, bg=cell["bg"],
                     font=self.emphasis if mixed else (*self.small, "bold")).pack(side="right" if mixed else "top")
        board.bind("<Configure>", lambda event: self._forecast(board, event.width))
        self._forecast(board, self.width)
        if not note:
            self.compact = False
            self.details = title, subtitle, board, caption
            board.bind("<Configure>", self._review_hint, add="+")
            self.label("改作请回工坊点「打开作品」。旧工坊用「重新编辑」打开下载件。",
                       SUBTLE, face=self.small, space=self.pad // 2)
        tk.Frame(self.frame, height=1, bg=HAIRLINE).pack(fill="x", pady=(self.pad, 12))
        self.label("未连接设备 · 以下操作可选", SUBTLE, face=self.small)
        # Give Tk word breaks at the boundaries between Chinese clauses.
        self.label(PRECAUTIONS.replace("。", "。 ").replace("，", "， ").rstrip(),
                   SUBTLE, face=self.small, space=6)
        scan = ttk.Button(self.frame, text="查找 LSL 来源", command=self.scan, style="Optional.TButton")
        self.optional = scan
        scan.pack(anchor="w", pady=(8, 2))
        scan.bind("<Return>", self._activate)
        scan.bind("<KP_Enter>", self._activate)
        self.actions("完成并关闭", self.close, "换个游戏", self.browse)

    @staticmethod
    def _forecast(board, width):
        mixed, *cells = board.winfo_children()
        # Width of a stacked result stays independent of the current layout.
        tile = max(w.winfo_reqwidth() for c in cells for w in c.winfo_children()) + 8
        wide = width >= len(cells) * (tile + 6)
        mixed.grid(row=0, column=0, columnspan=len(cells) if wide else 1, sticky="ew", pady=(0, 3))
        for index, cell in enumerate(cells):
            board.columnconfigure(index, weight=int(wide or index == 0), uniform="pair" if wide else "")
            name, result = cell.winfo_children()
            name.pack_configure(side="top" if wide else "left")
            result.pack_configure(side="top" if wide else "right")
            cell.grid(row=1 if wide else index + 1, column=index if wide else 0, sticky="ew",
                      padx=3 if wide and index == 1 else 0, pady=1)

    def browse(self):
        try:
            path = filedialog.askopenfilename(parent=self.root, title="选择下载的游戏或项目里的 index.html",
                                              filetypes=(("游戏 HTML", "*.html *.HTML"),))
        except (tk.TclError, OSError):
            self._keep_selection("文件选择窗口暂时不可用，请重试或用 --inspect 离线核对。")
            return
        finally:
            # A native file dialog can receive the matching key release.
            self.enter_down = False
        if path:
            self.select(path)
        else:
            self._keep_selection()

    def scan(self):
        try:
            self.game.verify()
        except InvalidGame as exc:
            self.select(None, str(exc))
            return
        except Notice as exc:
            self.review(str(exc), retry=True)
            return
        self.reset("02  核对信号", self._return_to_review)
        current = self.generation
        self.label("正在查找 LSL 来源", face=self.heading)
        self.label("这里只读取来源和通道信息。", SUBTLE, space=8)
        self.actions("取消", self._return_to_review)
        results = SimpleQueue()

        def search():
            try:
                results.put(discover())
            except Notice as exc:
                results.put(str(exc))

        def present():
            if current != self.generation:
                return
            try:
                result = results.get_nowait()
            except Empty:
                self.root.after(60, present)
                return
            if isinstance(result, str):
                self.review(result, retry=True)
            else:
                self.choose(result)

        try:
            Thread(target=search, daemon=True).start()
        except (OSError, RuntimeError):
            self.review("暂时无法启动查找，请稍后重试。", retry=True)
            return
        self.root.after(60, present)

    def choose(self, sources):
        self.reset("02  核对信号", self._return_to_review)
        self.label("选择来源与通道", face=self.heading)
        self.label("请在 Studio 对照完整的来源 ID。同名来源可能来自不同的电脑。", SUBTLE, space=6)
        self.label("LSL 来源", TEAL, face=self.small, space=12)
        self.source = ttk.Combobox(self.frame, state="readonly", font=self.body, width=20,
                                   values=[f"{i}   {s['name']}  ·  {s['rate_hz']:g} Hz"
                                           for i, s in enumerate(sources, 1)])
        self.source.pack(fill="x", pady=(4, 0))
        detail = self.label("尚未选择", SUBTLE, face=self.small, space=4)
        self.label("EEG 通道", TEAL, face=self.small, space=10)
        self.channel = ttk.Combobox(self.frame, state="disabled", font=self.body, width=20)
        self.channel.pack(fill="x", pady=(4, 0))
        hint = "下一步在本机浏览器打开游戏。点游戏里的开始按钮才接收真实信号。"
        self.message = self.label(hint, SUBTLE, face=self.small, space=12)

        def selected(event):
            if event.widget is self.source:
                source = sources[self.source.current()]
                detail.configure(text="ID   " + source["source_id"])
                self.channel.set("")
                self.channel.configure(values=source["channels"], state="readonly")
            self.go.state(["disabled" if self.channel.current() < 0 else "!disabled"])
            self.message.configure(text=hint, fg=SUBTLE)
            self.go.configure(text="打开游戏")

        def start():
            i, j = self.source.current(), self.channel.current()
            if i >= 0 and j >= 0:
                self.launch(sources[i], sources[i]["channels"][j])

        for box in (self.source, self.channel):
            # Scrolling the page must not silently change an input.
            self._bind_wheel(box)
            box.bind("<<ComboboxSelected>>", selected)
        self.actions("打开游戏", start, "返回", self._return_to_review)
        self.go.state(["disabled"])
        self.source.focus_set()

    def launch(self, source, channel):
        try:
            url = self.session.enter_context(self.game.open(source, channel))
        except InvalidGame as exc:
            self.select(None, str(exc))
            return
        except Notice as exc:
            self.message.configure(text=str(exc), fg=WARNING)
            self.go.configure(text="重试打开")
            self.view.update_idletasks()
            self.view.yview_moveto(1)
            return
        self.reset("03  本机游戏", self._return_to_review)
        self.label(self.game.title, face=self.heading)
        self.label(f"{describe(source)}  ·  {channel}", SUBTLE, face=self.small, space=4)
        self.label("请保留这个窗口，在游戏里点开始。\n连续 5 秒信号有效后才会显示分数。", space=14)
        self.label("浏览器没有打开时，复制下面的临时地址在本机访问。请勿分享。", SUBTLE, face=self.small, space=10)
        address = ttk.Entry(self.frame, font=self.small)
        address.insert(0, url)
        address.configure(state="readonly")
        address.pack(fill="x", pady=6)
        self.label("停止连接后，请在 Studio 关闭共享。测阻抗前先停止游戏。", WARNING, face=self.small)
        self.actions("停止连接", self._return_to_review, "重新打开", lambda: self.open_url(url))
        self.open_url(url)

    def open_lab(self, path):
        if not self.open_url(path.absolute().as_uri()):
            self.review("未能打开工坊。请在连接包解压目录中双击 MyNur-Lab-*.html。")

    @staticmethod
    def open_url(url):
        try:
            return webbrowser.open(url)
        except (webbrowser.Error, OSError):
            return False

    def close(self):
        self.session.close()
        self.root.destroy()


def run(path=None):
    try:
        root = tk.Tk()
    except tk.TclError:
        return False
    picker = Picker(root)
    try:
        picker.select(path)
        root.mainloop()
    finally:
        picker.session.close()
    return True
