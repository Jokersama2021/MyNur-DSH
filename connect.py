# SPDX-License-Identifier: Apache-2.0
"""Choose a downloaded MyNur game and a local input without typing a source ID."""

import argparse
import ast
from contextlib import contextmanager
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
import re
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
    from play_live import GameServer, UNREADABLE_GAME, read_blocked, read_bridge
    import projects
    from signals import simulate
except (ImportError, SyntaxError, OSError):
    if __name__ != "__main__":
        raise
    raise SystemExit(INCOMPLETE) from None


PALETTE_LABELS = {"aurora": "极光", "sunset": "晚霞"}
SCENES = {"steady": "稳定", "mixed": "综合", "poor_quality": "质量异常", "dropout": "断流"}
PRECAUTIONS = ("先在 Studio 检查信号质量。经授权后在可信网络上共享正常采集的 LSL。"
               "测阻抗前先停止连接，结束后关闭共享。")
NO_SOURCES = ("未找到可用来源。请在 Studio 核对采集和 LSL 共享，再查找。"
              "来源 ID 要唯一，EEG 通道需有名称和微伏单位。")
NO_LSL = ("查找失败。请按连接包 README.md 或源码 docs/connect.md 检查当前 Python 环境的 pylsl 和 liblsl，再重试。"
          "双击游戏 HTML 仍可离线试玩。")
BAD_GAME = "未通过作品校验。请选择原版游戏项目的 index.html 或在工坊点「下载作品」，不要用浏览器另存网页。"
MISSING_GAME = "找不到作品，文件可能已移动或改名。请从下载目录或新位置重新选择游戏 HTML。"
CHANGED_GAME = "游戏已移动或内容有变，请重新选择文件。"
TERMINAL_HINT = ('请在含 connect.py 的文件夹打开终端，沿用启动时的 Python 命令。\n'
                 '离线核对请用 python connect.py --inspect "我的游戏.html"（换成游戏的完整本地路径）。\n'
                 '需要连接时，请在交互式终端运行 python connect.py --text。')
SINGLE_GAME_HINT = "单个游戏文件以 .html 结尾。"


class Notice(Exception):
    """Short diagnostics for the local user. Never include a path or stream ID."""


class InvalidGame(Notice):
    """Choose a game again before attempting a connection."""


def _selection_error(exc):
    if exc.code == "game_busy":
        return Notice(UNREADABLE_GAME)
    if exc.code in ("template_unavailable", "bridge_unavailable"):
        return InvalidGame(INCOMPLETE)
    return InvalidGame(CHANGED_GAME)


@dataclass(frozen=True)
class Game:
    path: Path = field(repr=False)
    page: bytes = field(repr=False)
    title: str
    summary: str
    forecast: tuple[tuple[str, str], ...]
    preview_summary: str = ""
    preview_forecast: tuple[tuple[str, str], ...] = ()
    palette: str = ""
    template: str = ""
    threshold: float | None = None

    def verify(self):
        """Check before discovery. GameServer also checks before binding."""
        self.verify_page()
        try:
            read_bridge()
        except projects.ToolError as exc:
            raise _selection_error(exc) from None

    def verify_page(self):
        """Recheck the selected file without requiring the live receiver."""
        try:
            if projects.validated_page(self.path) == self.page:
                return
        except projects.ToolError as exc:
            raise _selection_error(exc) from None
        except (OSError, ValueError) as exc:
            if isinstance(exc, OSError) and read_blocked(exc):
                raise Notice(UNREADABLE_GAME) from None
        raise InvalidGame(CHANGED_GAME)

    @contextmanager
    def open(self, source, channel):
        """Keep a single local page available until the user stops it."""
        if channel not in source["channels"]:
            raise Notice("该通道不在所选来源中，请重新查找。")
        try:
            host = GameServer(self.path, source["source_id"], channel, expected_page=self.page)
        except projects.ToolError as exc:
            raise _selection_error(exc) from None
        except (ValueError, OSError):
            raise Notice("无法打开本机游戏，请检查文件及回环连接后重试。") from None
        with host:
            thread = Thread(target=host.serve_forever, kwargs={"poll_interval": .1}, daemon=True)
            try:
                thread.start()
            except (RuntimeError, OSError):
                raise Notice("本机游戏暂时无法启动。请稍后重试。") from None
            try:
                yield host.url
            finally:
                host.shutdown()
                thread.join()


def _game_hint(path):
    """Use names only to explain a failed validation. Never open another file."""
    name = path.name.lower()
    if name.endswith(".zip"):
        return ("请完整解压可信的 ZIP。 课堂包、学生包在 Lab.html 点「下载作品」。 "
                "项目选 index.html。 " + SINGLE_GAME_HINT)
    name = re.sub(r" \([0-9]+\)(?=\.html\Z)", "", name)
    if name == "从这里开始.html":
        return "若是合集首页，请在可信的合集里选「作品工坊」，点「下载作品」后再选游戏 HTML。"
    if name == "lab.html" or (name.startswith("mynur-lab-") and name.endswith(".html")):
        return "若是可信的作品工坊，请点「下载作品」后再选游戏 HTML。若是游戏，文件可能损坏，请重新导出。"
    if name in ("00-start.html", "replay.html"):
        return "若是课堂页面，请在可信的随包 Lab.html 点「下载作品」后再选游戏。若是游戏，文件可能损坏，请重新导出。"
    if path.suffix.lower() != ".html":
        return SINGLE_GAME_HINT + " 项目请直接选择其中的原版 index.html。 课堂包、学生包在可信的 Lab.html 点「下载作品」。"
    return BAD_GAME


def _settings(level, goal):
    # Scaling the shortest round-trip decimal keeps adjacent thresholds distinct.
    percentage = Decimal(str(abs(level))).scaleb(2).normalize()
    target = format(percentage, "E" if 0 < level < 1e-6 else "f")
    return f"门槛 {target}% · 目标 {goal} 星"


def _forecast(results):
    report = []
    for key, label in SCENES.items():
        run = results[key]
        outcome = f"第 {run['completed_at']} 秒达标" if run["completed"] else f"仅得 {run['stars']} 星"
        report.append((label, outcome))
    return tuple(report)


def inspect_game(path, *, preview=None):
    """Check and re-render the installed template. Do not load any user code."""
    if preview is not None:
        try:
            projects.check_game_preview(preview)
        except AttributeError:
            raise Notice(INCOMPLETE) from None
    try:
        path = Path(path).absolute()
        project, template, config = projects.load_game(path)
        page = projects._render(project, template, config)
    except projects.ToolError as exc:
        if exc.code == "template_unavailable":
            raise Notice(INCOMPLETE) from None
        if exc.code == "unsafe_path":
            hint = SINGLE_GAME_HINT if path.suffix.lower() != ".html" else ""
            raise InvalidGame(hint + "请检查文件夹名称，使用不含「..」的完整本地路径。请选择普通目录，避开链接和网络位置。") from None
        raise InvalidGame(_game_hint(path)) from None
    except (FileNotFoundError, NotADirectoryError):
        raise InvalidGame(MISSING_GAME if path.suffix.lower() == ".html" else _game_hint(path)) from None
    except (ValueError, OSError) as exc:
        if isinstance(exc, OSError) and read_blocked(exc):
            raise InvalidGame(UNREADABLE_GAME) from None
        raise InvalidGame(BAD_GAME) from None
    level, goal = config["threshold"], config["goal"]
    summary = f"{projects.TITLES[template]} · {project} · {_settings(level, goal)}"
    title = config["title"]
    if not projects.has_title_ink(title):
        title = f"未命名的{projects.TITLES[template]}"
        summary += "。建议先在作品工坊重新编辑标题。"
    # Only compare outcomes. Keep the verified page and its settings intact.
    try:
        run = simulate("all", level, goal, preview=preview)
        report = _forecast(run["results"])
        if not preview:
            return Game(path, page, title, summary, report, palette=config["palette"], template=template, threshold=level)
        trial = run["preview"]
        return Game(path, page, title, summary, report, _settings(trial["threshold"], trial["goal"]),
                    _forecast(trial["results"]), palette=config["palette"], template=template, threshold=level)
    except (KeyError, TypeError):
        # A partial update may leave an older signals module without previews.
        raise Notice(INCOMPLETE) from None


def discover():
    """One explicit, metadata-only search. No automatic fallback or default channel."""
    try:
        sources = list_sources()
    except (ImportError, RuntimeError, ValueError, OSError):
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
        ui = ast.parse((ROOT / "connect_ui.py").read_bytes(), "connect_ui.py")
        compile(ui, "connect_ui.py", "exec")
        if not any(isinstance(node, ast.FunctionDef) and node.name == "run" for node in ui.body):
            raise Notice(INCOMPLETE)
        if not (ROOT / "requirements-live.txt").read_bytes().strip():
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
    read_bridge(ROOT)
    print("MyNur Connect OK · 2 款游戏 · 4 种合成场景 · 未查找设备或启动连接。")


def _pipe_path(message):
    # A UTF-8 path can arrive on a Windows pipe configured for a local code page.
    # Choose one decoding before attempting to open any file.
    print(message, end="", flush=True)
    raw = sys.stdin.buffer.readline()
    for encoding in ("utf-8-sig", sys.stdin.encoding):
        try:
            return raw.decode(encoding).strip()
        except UnicodeDecodeError:
            continue
    raise Notice("无法读取路径，请用 UTF-8 输入或直接指定游戏文件。")


def _prompt(message, *, file_path=False):
    if sys.stdin is None:
        raise Cancelled
    if file_path and not sys.stdin.isatty() and hasattr(sys.stdin, "buffer"):
        reply = _pipe_path(message)
    else:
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


def show_report(game, *, show_settings=False):
    print(game.title)
    print(game.summary)
    print("36 秒合成试跑 · 不代表真实信号表现")
    for label, outcome in game.forecast:
        print(label, outcome, sep="  ")
    if show_settings:
        theme = PALETTE_LABELS[game.palette]
        print(f"模板 {projects.TITLES[game.template]}（{game.template}） · 配色 {theme}（{game.palette}） · 短名取自文件")
        # Whole percentages already map directly to the workshop slider.
        if game.threshold is not None and game.threshold != round(game.threshold, 2):
            print(f"原作门槛（threshold） {game.threshold}")
    if game.preview_summary:
        print(f"\n临时试算 · {game.preview_summary} · 原文件不变")
        saved = dict(game.forecast)
        for label, outcome in game.preview_forecast:
            print(f"试算·{label}  {outcome}（原作{saved[label]}）")


def _choose_game(path):
    # Keep a bad command-line argument a failure for noninteractive callers.
    retry = not path or (sys.stdin is not None and sys.stdin.isatty())
    while True:
        if not path:
            path = _prompt("输入或拖入游戏 HTML 文件路径（回车取消）> ", file_path=True)
            if path[0] + path[-1] in ("“”", "「」") and path[:-1].lower().endswith(".html"):
                print("请去掉路径两端的中文引号，再粘贴游戏 HTML 路径。", file=sys.stderr)
                path = None
                continue
            if path[0] in "\"'" and path.endswith(path[0]):
                path = path[1:-1]
            if not path:
                raise Cancelled
        try:
            return inspect_game(path)
        except InvalidGame as exc:
            if not retry:
                raise
            print(exc, file=sys.stderr)
            path = None


def text_mode(path):
    game = _choose_game(path)
    show_report(game)
    print("\n" + PRECAUTIONS)
    if _prompt("已核对，输入 1 查找 LSL 来源（回车取消）> ") != "1":
        raise Cancelled
    game.verify()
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


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse normally echoes unknown arguments, including fragments of an unquoted path.
        self.print_usage(sys.stderr)
        self.exit(2, '请只选一种模式，含空格的路径要加双引号。例如 python connect.py --inspect "我的游戏.html"\n')


def _preview_args(parser, args):
    if not (args.preview_threshold or args.preview_goal):
        return None
    if not args.inspect:
        parser.exit(2, '试算仅限离线核对。将原命令的模式改为 --inspect，保留游戏路径和试算参数。\n'
                       '未指定的门槛或目标沿用原作。命令开头示例：python connect.py --inspect "我的游戏.html"\n')
    preview = {}
    try:
        for key, values, convert in (("threshold", args.preview_threshold, float), ("goal", args.preview_goal, int)):
            if values:
                if len(values) != 1 or "_" in values[0]:
                    raise ValueError
                preview[key] = convert(values[0])
        # Validate before opening a file. Omitted values come from the game.
        projects.check_game_preview(preview)
    except AttributeError:
        parser.exit(1, INCOMPLETE + "\n")
    except (ValueError, projects.ToolError):
        parser.exit(2, "--preview-threshold 需为 0 到 1 的数字，例如 84% 填 0.84。"
                       "--preview-goal 需为 1 到 20 的整数。每项只填一次。\n")
    return preview


def main(argv=None):
    parser = _Parser(prog="connect.py", allow_abbrev=False,
                     description="双击游戏 HTML 即可离线试玩。Connect 可离线核对作品，也可接入 MyNur Studio 的本机 LSL。")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="离线自检安装内容")
    mode.add_argument("--inspect", action="store_true", help="只核对游戏并试跑合成输入")
    mode.add_argument("--text", action="store_true", help="在交互式终端核对游戏，按需选择 LSL 来源")
    mode.add_argument("--gui", action="store_true", help="打开本机选择窗口")
    parser.add_argument("--show-settings", action="store_true",
                        help="仅限 --inspect，附上原作模板、配色及非整数百分比的原始门槛")
    parser.add_argument("--preview-threshold", action="append", metavar="LEVEL",
                        help="仅限 --inspect，临时得星门槛 0 到 1，例如 0.84")
    parser.add_argument("--preview-goal", action="append", metavar="STARS",
                        help="仅限 --inspect，临时目标 1 到 20 星，未指定的设置沿用原作")
    parser.add_argument("game", nargs="?", metavar="GAME", help="工坊下载的游戏、项目的 index.html 或游戏目录")
    args = parser.parse_args(argv)
    if args.show_settings and not args.inspect:
        parser.exit(2, '--show-settings 只用于离线核对。示例：python connect.py --inspect "我的游戏.html" --show-settings\n')
    preview = _preview_args(parser, args)
    if args.inspect and not args.game:
        parser.exit(2, "--inspect 需要游戏 HTML 或项目目录。\n")
    if args.check and args.game:
        parser.exit(2, "--check 用于自检，核对游戏请改用 --inspect。\n")
    # pythonw.exe has no standard streams. Automation may close just stdin.
    no_streams = sys.stdin is None and sys.stdout is None and sys.stderr is None
    try:
        if args.check:
            check()
        elif args.inspect:
            show_report(inspect_game(args.game, preview=preview), show_settings=args.show_settings)
        elif (not args.gui and not args.text and not no_streams
              and (sys.stdin is None or not sys.stdin.isatty())):
            parser.print_help(file=sys.stdout if sys.stdout is not None else sys.stderr)
        else:
            if not args.text:
                try:
                    import connect_ui
                except (ImportError, SyntaxError, OSError):
                    connect_ui = None
                if connect_ui and not callable(getattr(connect_ui, "run", None)):
                    raise Notice(INCOMPLETE)
                if connect_ui and connect_ui.run(args.game):
                    return 0
                if args.gui or sys.stdin is None:
                    raise Notice("当前无法打开选择窗口。双击游戏 HTML 即可离线试玩。\n" + TERMINAL_HINT)
                print("选择窗口不可用，已切换到终端。先离线核对工坊下载的游戏 HTML 或项目里的 index.html。")
            if sys.stdin is None:
                raise Notice("当前没有输入流。" + TERMINAL_HINT)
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
