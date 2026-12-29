# SPDX-License-Identifier: Apache-2.0
"""Choose a downloaded MyNur game and a local input without typing a source ID."""

import argparse
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import webbrowser

ROOT = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))
    for console in (sys.stdout, sys.stderr):
        if console is not None:
            console.reconfigure(encoding="utf-8")

INCOMPLETE = "连接器文件不完整，请把整个 MyNur-Connect 压缩包解压到新目录后重试。"
try:
    from mynur_signal import list_sources
    from play_live import GameServer
    import projects
    from signals import simulate
except (ImportError, SyntaxError, OSError):
    if __name__ != "__main__":
        raise
    raise SystemExit(INCOMPLETE) from None


SCENES = {"steady": "稳定", "mixed": "综合", "poor_quality": "质量异常", "dropout": "断流"}
PRECAUTIONS = ("先在 Studio 检查信号质量。经授权后在可信网络上共享正常采集的 LSL。"
               "测阻抗前先停止连接，结束后关闭共享。")
NO_SOURCES = ("没有找到可选的 MyNur EEG 来源。请检查 Studio 是否正在正常采集并共享 LSL，"
              "来源 ID 是否唯一，通道是否有名称和微伏单位。")
BAD_GAME = "请选择从作品工坊下载的游戏 HTML 或原版游戏目录。不要选工坊本身、压缩包或改过代码的页面。"
NO_LSL = "无法查找信号源。请按说明检查 pylsl、liblsl 和本机共享设置。仍可离线试玩。"


class Notice(Exception):
    """Short diagnostics for the local user. Never include a path or stream ID."""


@dataclass(frozen=True)
class Game:
    path: Path = field(repr=False)
    page: bytes = field(repr=False)
    title: str
    summary: str
    forecast: tuple[tuple[str, str], ...]

    @contextmanager
    def open(self, source, channel):
        """Keep a single local page available until the user stops it."""
        if channel not in source["channels"]:
            raise Notice("该通道不在所选来源中，请重新查找。")
        try:
            host = GameServer(self.path, source["source_id"], channel, expected_page=self.page)
        except (projects.ToolError, FileNotFoundError, NotADirectoryError):
            raise Notice("游戏已移动或内容有变，请重新选择文件。") from None
        except (ValueError, OSError):
            raise Notice("无法打开本机游戏，请检查文件及回环连接后重试。") from None
        with host:
            thread = Thread(target=host.serve_forever, kwargs={"poll_interval": .1}, daemon=True)
            thread.start()
            try:
                yield host.url
            finally:
                host.shutdown()
                thread.join()


def inspect_game(path):
    """Check and re-render the installed template. Do not load any user code."""
    try:
        path = Path(path).absolute()
        project, template, config = projects.load_game(path)
        page = projects._render(project, template, config)
    except projects.ToolError as exc:
        raise Notice(INCOMPLETE if exc.code == "template_unavailable" else BAD_GAME) from None
    except (ValueError, OSError):
        raise Notice(BAD_GAME) from None
    level, goal = config["threshold"], config["goal"]
    summary = f"{projects.TITLES[template]} · {project} · 门槛 {level * 100:.8g}% · 目标 {goal} 星"
    report = []
    for key, label in SCENES.items():
        run = simulate(key, level, goal)
        outcome = f"第 {run['completed_at']} 秒达标" if run["completed"] else f"仅得 {run['stars']} 星"
        report.append((label, outcome))
    title = config["title"]
    if not projects.has_title_ink(title):
        title = f"未命名的{projects.TITLES[template]}"
        summary += "。建议先在作品工坊重新编辑标题。"
    return Game(path, page, title, summary, tuple(report))


def discover():
    """One explicit, metadata-only search. No automatic fallback or default channel."""
    try:
        sources = list_sources()
    except (RuntimeError, ValueError, OSError):
        raise Notice(NO_LSL) from None
    # A displayed choice must unambiguously identify the exact selected label.
    sources = [s for s in sources if s["channels"] and all(
        text.isprintable() and text.strip() == text and text
        for text in (s["source_id"], s["name"], *s["channels"]))]
    if not sources:
        raise Notice(NO_SOURCES)
    return sources


def describe(source):
    return f"{source['name']}  ·  {source['rate_hz']:g} Hz  ·  ID {source['source_id']}"


def check():
    """Exercise both installed templates without loading pylsl or starting a listener."""
    # Check the optional GUI syntax even on machines without Tk or a display.
    try:
        ui = (ROOT / "connect_ui.py").read_bytes()
        compile(ui, "connect_ui.py", "exec")
        if not ui.strip() or not (ROOT / "requirements-live.txt").read_bytes().strip():
            raise Notice(INCOMPLETE)
    except (SyntaxError, ValueError, OSError):
        raise Notice(INCOMPLETE) from None
    with TemporaryDirectory(prefix="mynur-") as tmp:
        root = Path(tmp).resolve()
        for preset in projects.TITLES:
            name = "mynur-" + preset
            projects.run_tool(root, "create_project", {"project_id": name, "template_id": preset})
            directory = root / name
            game = inspect_game(directory / "index.html")
            if game.page != projects.validated_page(directory) or game.page.count(b"</head>") != 1:
                raise Notice("模板核对未通过，请重新解压完整的连接包。")
    if b"new EventSource" not in (ROOT / "live.js").read_bytes():
        raise Notice("缺少本机游戏接收器，请重新解压。")
    print("MyNur Connect OK · 2 款游戏 · 4 种合成场景 · 未查找设备或启动连接。")


def _prompt(message):
    try:
        reply = input(message).strip()
    except EOFError:
        reply = ""
    if not reply or reply.lower() == "q":
        raise Cancelled
    return reply


class Cancelled(Exception):
    pass


def choose(options, label):
    for i, option in enumerate(options, 1):
        print(f"  {i}   {option}")
    while True:
        value = _prompt(label + "编号（回车取消）> ")
        if value.isascii() and value.isdecimal() and len(value) <= 8 and 1 <= int(value) <= len(options):
            return int(value) - 1
        print("请输入上方的编号，或按回车退出。")


def show_report(game):
    print(game.title)
    print(game.summary)
    print("36 秒合成试跑 · 不代表真实信号表现")
    for label, outcome in game.forecast:
        print(label, outcome, sep="  ")


def text_mode(path):
    if not path:
        path = _prompt("输入或拖入游戏 HTML 文件路径（回车取消）> ")
        if path[0] in "\"'" and path.endswith(path[0]):
            path = path[1:-1]
        if not path:
            raise Cancelled
    game = inspect_game(path)
    show_report(game)
    print("\n" + PRECAUTIONS)
    if _prompt("已核对，输入 1 查找 LSL 来源（回车取消）> ") != "1":
        raise Cancelled
    sources = discover()
    source = sources[choose([describe(s) for s in sources], "来源")]
    channel = source["channels"][choose(source["channels"], "EEG 通道")]
    print(describe(source), " · ", channel)
    if _prompt("确认来源与通道，输入 1 打开游戏（回车取消）> ") != "1":
        raise Cancelled
    with game.open(source, channel) as url:
        print("在游戏中点开始才接收信号。若浏览器未打开，请在本机访问下方临时链接。")
        print(url, flush=True)
        try:
            webbrowser.open(url)
        except (webbrowser.Error, OSError):
            pass
        try:
            input("按回车停止本机连接 > ")
        except EOFError:
            pass
    print("连接已停止。请在 Studio 关闭共享。")


def main(argv=None):
    parser = argparse.ArgumentParser(description="用 MyNur Studio 的本机 LSL 玩自己的游戏。", allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="离线自检安装内容")
    mode.add_argument("--inspect", action="store_true", help="只核对游戏并试跑合成输入")
    mode.add_argument("--text", action="store_true", help="在终端按编号选择")
    mode.add_argument("--gui", action="store_true", help="打开本机选择窗口")
    parser.add_argument("game", nargs="?", metavar="GAME", help="工坊下载的游戏 HTML 或 MyNur 游戏目录")
    args = parser.parse_args(argv)
    if args.inspect and not args.game:
        parser.error("--inspect 需要游戏 HTML 或项目目录。")
    if args.check and args.game:
        parser.error("--check 用于自检，核对游戏请改用 --inspect。")
    try:
        if args.check:
            check()
        elif args.inspect:
            show_report(inspect_game(args.game))
        elif not args.gui and not args.text and (sys.stdin is None or not sys.stdin.isatty()):
            parser.print_help()
        else:
            if not args.text:
                try:
                    import connect_ui
                except (ImportError, SyntaxError, OSError):
                    connect_ui = None
                if connect_ui and connect_ui.run(args.game):
                    return 0
                if args.gui:
                    raise Notice("当前无法打开选择窗口。请改用 python connect.py --text。")
            text_mode(args.game)
    except (KeyboardInterrupt, Cancelled):
        print("已退出。若已开启共享，请在 Studio 关闭。")
    except Notice as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except (OSError, ValueError, projects.ToolError):
        print(INCOMPLETE, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
