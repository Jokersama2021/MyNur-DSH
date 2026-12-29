# SPDX-License-Identifier: Apache-2.0
"""Optional local picker. Tk is imported only when an operator asks for a window."""

from contextlib import ExitStack
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Thread
import tkinter as tk
from tkinter import filedialog, font, ttk
import webbrowser

from connect import Notice, PRECAUTIONS, describe, discover, inspect_game


PAPER, INK, TEAL = "#f8faf7", "#102e2b", "#145649"
SUBTLE, HAIRLINE, WARNING = "#49645e", "#d5e1dc", "#9d3c20"


class Picker:
    def __init__(self, root):
        self.root = root
        self.game = None
        self.session = ExitStack()
        self.generation = 0
        root.title("MyNur Connect")
        root.configure(bg=PAPER)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", lambda event: self.close())
        default = font.nametofont("TkDefaultFont")
        families = set(font.families())
        family = next((f for f in ("Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC")
                       if f in families), default.cget("family"))
        self.body = (family, 11)
        self.heading = (family, 19, "bold")
        self.small = (family, 10)
        self.width = min(int(root.winfo_fpixels("4.65i")), root.winfo_screenwidth() - 96)
        self.pad = max(16, int(root.winfo_fpixels("0.2i")))
        style = ttk.Style(root)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("TButton", background=PAPER, foreground=TEAL, font=self.body,
                        bordercolor=HAIRLINE, lightcolor=PAPER, darkcolor=PAPER, padding=(12, 7))
        style.map("TButton", background=[("active", "#e4f0ea")])
        style.configure("Go.TButton", foreground="white", background=TEAL, bordercolor=TEAL,
                        lightcolor=TEAL, darkcolor=TEAL)
        style.map("Go.TButton", background=[("disabled", "#cfdbd6"), ("active", "#0a4036")],
                  foreground=[("disabled", "#506760")])
        style.configure("TCombobox", padding=5, bordercolor=HAIRLINE, arrowsize=14)
        style.map("TCombobox", fieldbackground=[("readonly", "white")],
                  foreground=[("readonly", INK)], selectbackground=[("readonly", "white")],
                  selectforeground=[("readonly", INK)])
        root.option_add("*TCombobox*Listbox.font", self.body)
        self.frame = tk.Frame(root, bg=PAPER, padx=self.pad, pady=self.pad)
        self.frame.pack(fill="both", expand=True)
        root.resizable(False, False)

    def reset(self, step):
        self.generation += 1
        for child in self.frame.winfo_children():
            child.destroy()
        self.label(f"MyNur   /   {step}", TEAL, face=self.small)
        tk.Frame(self.frame, height=1, width=self.width, bg=HAIRLINE).pack(fill="x", pady=(8, 12))

    def label(self, text, color=INK, *, face=None, space=0):
        widget = tk.Label(self.frame, text=text, bg=PAPER, fg=color, font=face or self.body,
                          justify="left", anchor="w", wraplength=self.width, padx=0, pady=0)
        widget.pack(fill="x", pady=(space, 0))
        return widget

    def actions(self, primary, go, secondary=None, back=None):
        bar = tk.Frame(self.frame, bg=PAPER)
        bar.pack(fill="x", pady=(self.pad, 0))
        self.go = ttk.Button(bar, text=primary, command=go, style="Go.TButton")
        self.go.pack(side="right")
        if secondary:
            ttk.Button(bar, text=secondary, command=back).pack(side="left")
        self.go.focus_set()

    def select(self, path=None, note=""):
        self.session.close()
        self.game = None
        if path:
            try:
                self.game = inspect_game(path)
            except Notice as exc:
                note = str(exc)
        self.reset("01  选择作品")
        if not self.game:
            self.label("打开你的游戏", face=self.heading)
            self.label("选择工坊下载的游戏，先用合成信号试一局。", SUBTLE, space=8)
            self.label("第一次玩？在作品工坊里选游戏，改好后点下载。", SUBTLE, space=8)
            if note:
                self.label(note, WARNING, space=8)
            labs = [p for p in Path(__file__).parent.glob("MyNur-Lab-*.html")
                    if p.is_file() and not p.is_symlink()]
            if len(labs) == 1:
                self.actions("选择游戏 HTML", self.browse, "打开作品工坊",
                             lambda: self.open_url(labs[0].absolute().as_uri()))
            else:
                self.actions("选择游戏 HTML", self.browse)
            return
        self.label(self.game.title, face=self.heading)
        self.label(self.game.summary, SUBTLE, face=self.small, space=4)
        self.label("36 秒合成试跑", TEAL, space=14)
        board = tk.Frame(self.frame, bg=PAPER)
        board.pack(fill="x", pady=(4, 0))
        board.columnconfigure(0, weight=1, uniform="pair")
        board.columnconfigure(1, weight=1, uniform="pair")
        for index, (name, outcome) in enumerate(self.game.forecast):
            cell = tk.Frame(board, bg="#e9f1ec", padx=9, pady=5)
            cell.grid(row=index // 2, column=index % 2, sticky="ew", padx=(0, 3), pady=1)
            tk.Label(cell, text=name, fg=TEAL, bg=cell["bg"], font=self.small).pack(side="left")
            tk.Label(cell, text=outcome, fg=INK, bg=cell["bg"], font=self.small).pack(side="right")
        self.label(PRECAUTIONS, SUBTLE, face=self.small, space=12)
        if note:
            self.label(note, WARNING, space=8)
        self.actions("查找 LSL 来源", self.scan, "换个游戏", self.browse)

    def browse(self):
        path = filedialog.askopenfilename(parent=self.root, title="选择作品工坊下载的游戏",
                                          filetypes=(("游戏 HTML", "*.html *.HTML"),))
        if path:
            self.select(path)

    def scan(self):
        self.reset("02  核对信号")
        current = self.generation
        self.label("正在查找 LSL 来源", face=self.heading)
        self.label("这里只读取来源和通道信息。", SUBTLE, space=8)
        self.actions("取消", lambda: self.select(self.game.path))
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
                self.select(self.game.path, result)
            else:
                self.choose(result)

        Thread(target=search, daemon=True).start()
        self.root.after(60, present)

    def choose(self, sources):
        self.reset("02  核对信号")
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
        self.label("下一步在本机浏览器打开游戏。点游戏里的开始按钮才接收信号。", SUBTLE, face=self.small, space=12)

        def selected(event):
            source = sources[self.source.current()]
            detail.configure(text="ID   " + source["source_id"])
            self.channel.set("")
            self.channel.configure(values=source["channels"], state="readonly")
            self.go.state(["disabled"])

        def start():
            i, j = self.source.current(), self.channel.current()
            if i >= 0 and j >= 0:
                self.launch(sources[i], sources[i]["channels"][j])

        self.source.bind("<<ComboboxSelected>>", selected)
        self.channel.bind("<<ComboboxSelected>>", lambda e: self.go.state(["!disabled"]))
        self.actions("打开游戏", start, "返回", lambda: self.select(self.game.path))
        self.go.state(["disabled"])
        self.source.focus_set()

    def launch(self, source, channel):
        try:
            url = self.session.enter_context(self.game.open(source, channel))
        except Notice as exc:
            self.select(None, str(exc))
            return
        self.reset("03  本机游戏")
        self.label(self.game.title, face=self.heading)
        self.label(f"{describe(source)}  ·  {channel}", SUBTLE, face=self.small, space=4)
        self.label("请保留这个窗口，在游戏里点开始。\n连续 5 秒信号有效后才会显示分数。", space=14)
        self.label("浏览器没有打开时，复制下面的临时地址在本机访问。请勿分享。", SUBTLE, face=self.small, space=10)
        address = ttk.Entry(self.frame, font=self.small)
        address.insert(0, url)
        address.configure(state="readonly")
        address.pack(fill="x", pady=6)
        self.label("停止连接后，请在 Studio 关闭共享。测阻抗前先停止游戏。", WARNING, face=self.small)
        self.actions("停止连接", lambda: self.select(self.game.path), "重新打开", lambda: self.open_url(url))
        self.open_url(url)

    @staticmethod
    def open_url(url):
        try:
            webbrowser.open(url)
        except (webbrowser.Error, OSError):
            pass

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
