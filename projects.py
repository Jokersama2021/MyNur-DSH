"""Render a fixed, local HTML template. Never execute or import project files."""

import argparse
import errno
import json
import os
import re
import stat
import unicodedata
from pathlib import Path

from signals import SCENARIOS, simulate, timeline

TITLES = {"lighthouse": "星港灯塔", "racer": "逐光飞车"}
DEFAULTS = {"threshold": 0.6, "goal": 5, "palette": "aurora"}
PALETTES = ("aurora", "sunset")
ID_PATTERN = r"^[a-z][a-z0-9_-]{0,39}$"
_RESERVED = re.compile(r"con|prn|aux|nul|com[0-9]|lpt[0-9]")
RESERVED_ID_PATTERN = rf"^(?:{_RESERVED.pattern})$"
TEMPLATE_HINT = ("请将 ZIP 完整解压到新目录，或在 DSH 中重新安装插件。"
                 "在含 server.py 的目录运行 python server.py --check。")
_WORKSHOP_HINT = ("工坊下载的单个 HTML 可双击试玩。要修改，请在工坊点「打开作品」（0.3.2 点「重新编辑」）。"
                  "核对文件请用 Connect，勿从文件名猜短名。")
# Output folders follow Windows filename rules, independently of project IDs.
_WINDOWS_DEVICE = re.compile(r"CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³]", re.I | re.ASCII)
_TEMPLATES = Path(__file__).resolve().parent / "templates"
_MARKER = b"__MYNUR_DATA__"
_MAX_TEMPLATE = 2 * 1024 * 1024
_MAX_DATA = 32 * 1024
_ESCAPES = {ord(c): f"\\u{ord(c):04x}" for c in "<>&\u2028\u2029"}

# Keep the original standalone program byte-for-byte for all ordinary projects.
# Only the display of a threshold beyond the original formatter's precision
# changes. Both script fragments are fixed; no project data becomes JavaScript.
_LEVEL_PLACES = {"lighthouse": 6, "racer": 4}  # original decimals in [0, 1] units
_LEVEL_DISPLAY = (
    "percent(threshold)",
    "threshold.toLocaleString('en-US', {style:'percent', maximumSignificantDigits:17, "
    "notation:threshold < 1e-6 ? 'scientific' : 'standard'})",
)


def _needs_fine_level(template_id, level):
    return level != round(level, _LEVEL_PLACES[template_id])


def _level_edits(template_id):
    # In the racer the advice replaces the entire rule while idle and at the
    # finish. Keep the actual threshold visible alongside the suggested one.
    if template_id == "racer":
        return (_LEVEL_DISPLAY, ("return '本局最多 '", "return '门槛 ' + $('target').textContent + ' · 最多 '"))
    return (_LEVEL_DISPLAY,)


def _level_tail(template_id, tail):
    for old, new in _level_edits(template_id):
        if old.encode() not in tail:
            raise ToolError("template_unavailable", "游戏模板不匹配。" + TEMPLATE_HINT)
        tail = tail.replace(old.encode(), new.encode())
    return tail


class ToolError(Exception):
    """Only these fixed, path-free diagnostics may be returned to a client."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def project_io_message(exc, *, reading_config=False, reading_project=False):
    """Describe a local I/O failure without forwarding filenames or OS text."""
    winerror = getattr(exc, "winerror", None)
    if exc.errno == errno.ENOSPC or winerror in (39, 112):
        return "磁盘空间不足，请先腾出空间。"
    # Windows reports sharing and lock violations as permission errors too.
    if winerror in (32, 33) or exc.errno == errno.EBUSY:
        return "文件或目录被占用，请先关闭占用它的程序。"
    if isinstance(exc, PermissionError) or exc.errno == errno.EROFS:
        # The Windows CRT may report a sharing violation as EACCES alone.
        occupied = "文件也可能被其他程序占用。" if os.name == "nt" and winerror is None else ""
        if reading_config:
            return "请检查配置文件的读取权限。" + occupied
        if reading_project:
            return "请检查作品目录和文件的读取权限。Check read access to the project folder and files." + occupied
        return "请检查输出目录是否只读，确认写入权限后重试。Check write access to the output folder." + occupied
    return "无法访问文件或目录，请核对本地路径和存储位置是否可用。"


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate field")
        result[key] = value
    return result


def _invalid_number(_):
    raise ValueError("Invalid JSON number")


def parse_json(text):
    return json.loads(text, object_pairs_hook=_unique, parse_constant=_invalid_number)


def _project_id(value):
    if (not isinstance(value, str) or not re.fullmatch(ID_PATTERN, value)
            or _RESERVED.fullmatch(value)):
        hint = _WORKSHOP_HINT if isinstance(value, str) and value.lower().endswith(".html") else ""
        raise ToolError("invalid_id", "project_id 只填文件夹短名，例如 harbor/index.html 填 harbor，book/main.py 填 book。"
                        "需以小写字母开头，限 1–40 位小写字母、数字、_ 或 -，避开设备名。" + hint)
    return value


def has_title_ink(title):
    """A lone combining mark, variation selector or blank cell cannot name a game."""
    return any(not ch.isspace() and not unicodedata.category(ch).startswith("M")
               and ch not in "\u115f\u1160\u2800\u3164\uffa0" for ch in title)


def _check_goal(level, goal, code):
    if type(level) not in (int, float) or not 0 <= level <= 1:
        raise ToolError(code, "threshold 需为 0 到 1 的数字，例如 84% 填 0.84。")
    if type(goal) is not int or not 1 <= goal <= 20:
        raise ToolError(code, "目标星数 goal 需为 1 到 20 的整数。")


def check_game_preview(preview):
    """Validate just the overrides. Saved values are checked when loading the game."""
    if not isinstance(preview, dict) or preview.keys() - {"threshold", "goal"}:
        raise ToolError("invalid_preview", "preview 只接受临时门槛 threshold 和目标星数 goal。")
    _check_goal(preview.get("threshold", DEFAULTS["threshold"]), preview.get("goal", DEFAULTS["goal"]),
                "invalid_preview")


def _config(template_id, options, *, reopening=False):
    if not isinstance(template_id, str) or template_id not in TITLES:
        raise ToolError("invalid_template", "请选择 lighthouse 或 racer。")
    if not isinstance(options, dict) or options.keys() - {"title", *DEFAULTS}:
        raise ToolError("invalid_config", "只支持 title、threshold、goal 和 palette。")
    config = {"title": TITLES[template_id], **DEFAULTS, **options}
    title = config["title"]
    if (not isinstance(title, str) or not title.strip() or len(title) > 32
            or (not reopening and not has_title_ink(title))
            or any(unicodedata.category(c) in ("Cc", "Cs", "Cf") for c in title)):
        raise ToolError("invalid_config", "标题需为 1–32 个字符，不能全为空白或包含控制字符。")
    _check_goal(config["threshold"], config["goal"], "invalid_config")
    if config["palette"] not in PALETTES:
        raise ToolError("invalid_config", "palette 需为 aurora 或 sunset。")
    return config


def _linked(info):
    # Junctions and other Windows reparse points are not always is_symlink().
    return stat.S_ISLNK(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def _check_directory(directory):
    info = directory.lstat()
    if _linked(info) or not stat.S_ISDIR(info.st_mode):
        raise ToolError("unsafe_path", "请选择本地普通目录，不能使用链接或重解析点。")


def check_windows_parts(parts):
    """Reject ambiguous Windows names before creating any parent directories."""
    for part in parts:
        # Windows counts UTF-16 code units, so a supplementary character takes two.
        if len(part.encode("utf-16-le", errors="surrogatepass")) > 255 * 2:
            raise ToolError("unsafe_path", "Windows 目录名过长，请缩短单个文件夹的名称。")
        if (part.endswith((" ", ".")) or re.search(r'[<>:"|?*\x00-\x1f]', part)
                or _WINDOWS_DEVICE.fullmatch(part.partition(".")[0].rstrip(" "))):
            raise ToolError("unsafe_path", "请使用有效的 Windows 目录名，避开非法字符、末尾空格或句点和设备保留名。")


class CreationParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse includes unrecognized tokens, often fragments of a local path.
        self.fail('请核对选项及取值，含空格的路径请加双引号，例如 --output-root "my games"。')

    def fail(self, safe_message):
        super().error(safe_message)


def creation_root(argument):
    """Allow deliberate relative CLI paths. Shared settings must be independent of cwd."""
    if argument is None:
        configured = os.environ.get("MYNUR_HARNESS_OUTPUT")
        if not configured:
            return Path.home() / "MyNur" / "Projects"
        path = Path(configured)
        if not path.is_absolute():
            raise ToolError("unsafe_path", "请将 MYNUR_HARNESS_OUTPUT 设为作品父目录的绝对路径。")
        return path
    if not argument.strip():
        raise ToolError("unsafe_path", "--output-root 不能为空。请指定作品父目录，若要使用当前目录，请填「.」。")
    path = Path(argument)
    if path.anchor and not path.is_absolute():
        raise ToolError("unsafe_path", "请填写含盘符和根目录的完整路径，或用 ./games 明确指定相对目录。")
    return path.absolute()


def _check_root(root, create):
    # Only the human-supplied launch argument can set this boundary.
    if (not root.is_absolute() or ".." in root.parts or root == root.parent
            or (os.name == "nt" and not re.fullmatch(r"[a-zA-Z]:", root.drive))):
        raise ToolError("unsafe_path", "请指定本地独立输出目录的绝对路径。")
    # Validate even the parts after a missing parent, before any lookup or mkdir.
    if os.name == "nt":
        check_windows_parts(root.parts[1:])
    for directory in (*reversed(root.parents), root):
        try:
            _check_directory(directory)
        except FileNotFoundError:
            if os.name == "nt" and directory == directory.parent:
                raise ToolError("unsafe_path", "找不到作品目录所在的驱动器，请检查盘符。") from None
            if not create:
                raise
            directory.mkdir(mode=0o700, exist_ok=True)
            _check_directory(directory)


def _read_regular(path, limit, *, installed=False):
    # pnpm can hard-link immutable package files to its content store.
    # Writable projects must always be standalone files.
    before = path.lstat()
    if (not stat.S_ISREG(before.st_mode) or _linked(before)
            or (not installed and before.st_nlink != 1) or before.st_size > limit):
        raise ToolError("unsafe_file", "需要大小合规、没有链接的普通文件。")
    with path.open("rb") as stream:
        current = os.fstat(stream.fileno())
        if not os.path.samestat(before, current) or (not installed and current.st_nlink != 1):
            raise ToolError("unsafe_file", "文件已更换，请重新校验。")
        data = stream.read(limit + 1)
    if len(data) > limit or len(data) != before.st_size:
        raise ToolError("unsafe_file", "文件大小异常，请重新校验。")
    return data


def _template(template_id):
    try:
        _check_directory(_TEMPLATES)
        html = _read_regular(_TEMPLATES / (template_id + ".html"), _MAX_TEMPLATE, installed=True)
        html.decode("utf-8")
        if html.count(_MARKER) == 1:
            return html.replace(b"\r\n", b"\n").split(_MARKER)
    except (OSError, UnicodeError, ToolError):
        pass
    raise ToolError("template_unavailable", "游戏模板缺失或格式不正确。" + TEMPLATE_HINT)


def _payload(project_id, template_id, config):
    data = {
        "project_id": project_id,
        "template_id": template_id,
        "config": config,
        "scenarios": {name: timeline(name) for name in SCENARIOS},
    }
    text = json.dumps(data, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return text.translate(_ESCAPES).encode("utf-8")


def _render(project_id, template_id, config):
    prefix, suffix = _template(template_id)
    if _needs_fine_level(template_id, config["threshold"]):
        suffix = _level_tail(template_id, suffix)
    return prefix + _payload(project_id, template_id, config) + suffix


def load_game(path: Path) -> tuple[str, str, dict]:
    """Verify a locally chosen project directory or a renamed offline download."""
    path = Path(path).absolute()
    if path.suffix.lower() == ".html":
        _check_root(path.parent, create=False)
        if os.name == "nt" and ":" in path.name:
            raise ToolError("unsafe_path", "请选择本地普通 HTML 文件。")
        return _load_html(path)
    project_id = _project_id(path.name)
    template_id, config = _load(path.parent, project_id)
    return project_id, template_id, config


def validated_page(directory: Path) -> bytes:
    """Rebuild either input with installed code. Never serve the submitted bytes."""
    return _render(*load_game(directory))


def _write_project(root, project_id, payloads, *, subfolders=()):
    """Reserve one new project. All paths below it come from the installed allowlist."""
    _check_root(root, create=True)
    directory = root / project_id
    try:
        directory.mkdir(mode=0o700)
    except FileExistsError:
        raise ToolError("already_exists", "同名文件或目录已存在，原有文件未改。若是已有作品，请按原短名核对。"
                        "要另建作品，请换一个文件夹短名（project_id）。") from None
    try:
        _check_directory(directory)
        for folder in subfolders:
            (directory / folder).mkdir(mode=0o700)
        for relative, data in payloads.items():
            path = directory / relative
            _check_directory(path.parent)
            with path.open("xb") as stream:
                if stream.write(data) != len(data):
                    raise OSError(errno.EIO, "Incomplete project file")
    except OSError as exc:
        # Never remove or resume a partially created directory. Another process
        # may already be using it. A retry with the old ID cannot succeed.
        raise ToolError("io_error", project_io_message(exc) + "请保留已生成的目录，换新短名创建。") from None


def _load(root, project_id):
    try:
        _check_root(root, create=False)
        _check_directory(root / project_id)
        _, template_id, config = _load_html(root / project_id / "index.html", project_id)
    except FileNotFoundError:
        raise ToolError("not_found", "找不到 index.html。请核对作品短名和输出根目录（作品文件夹的上一级）。"
                        "改动根目录后重启服务再核对，勿同名新建。另建作品请换个短名。"
                        "Python 项目请用 validate_ssvep_project。" + _WORKSHOP_HINT) from None
    return template_id, config


def _load_html(path, expected_id=None):
    html = _read_regular(path, _MAX_TEMPLATE + _MAX_DATA)
    html = html.replace(b"\r\n", b"\n")
    # Do not scrape arbitrary script text. Match the installed template and
    # reconstruct its complete expected payload, including all synthetic frames.
    incomplete = False
    for template_id in TITLES:
        try:
            prefix, suffix = _template(template_id)
        except ToolError:
            # Only a missing or unreadable installed template is a package
            # error. Another template may still verify the selected work.
            incomplete = True
            continue
        try:
            if not html.startswith(prefix):
                continue
            precise = not html.endswith(suffix)
            if precise:
                suffix = _level_tail(template_id, suffix)
                if not html.endswith(suffix):
                    continue
            raw = html[len(prefix):len(html) - len(suffix)]
            if len(raw) > _MAX_DATA:
                continue
            data = parse_json(raw.decode("utf-8"))
            if not isinstance(data, dict) or data.get("template_id") != template_id:
                continue
            project_id = _project_id(data.get("project_id"))
            config = _config(template_id, data.get("config"), reopening=True)
            if precise and not _needs_fine_level(template_id, config["threshold"]):
                continue
            if raw != _payload(project_id, template_id, config):
                continue
        except (ValueError, RecursionError, ToolError):
            continue
        if expected_id is not None and project_id != expected_id:
            raise ToolError("invalid_project", "目录名与网页中的作品短名不一致。请核对文件，"
                            "若改过目录名，请恢复创建时的原短名。" + _WORKSHOP_HINT)
        return project_id, template_id, config
    if incomplete:
        raise ToolError("template_unavailable", "游戏模板缺失或格式不正确。" + TEMPLATE_HINT)
    raise ToolError("invalid_project", "内容与已安装模板或合成规则不一致，请核对作品和插件版本。")


def run_tool(root: Path, name: str, args: dict) -> dict:
    if name == "list_templates":
        return {"ok": True, "templates": [
            {"template_id": key, "title": title, "config": {"title": title, **DEFAULTS}}
            for key, title in TITLES.items()
        ], "scenarios": list(SCENARIOS)}
    project_id = _project_id(args.get("project_id"))
    result = {"ok": True, "project_id": project_id, "entry": project_id + "/index.html"}
    if name == "create_project":
        template_id = args.get("template_id", "lighthouse")
        config = _config(template_id, args.get("config", {}))
        html = _render(project_id, template_id, config)
        _write_project(root, project_id, {"index.html": html})
    else:
        template_id, config = _load(root, project_id)
        if name == "simulate_project":
            scenario = args.get("scenario", "mixed")
            if scenario not in (*SCENARIOS, "all"):
                raise ToolError("invalid_scenario", "请选 mixed、steady、poor_quality、dropout，或用 all 对照四种场景。")
            preview = args.get("preview", {})
            check_game_preview(preview)
            result.update(simulate(scenario, config["threshold"], config["goal"], preview=preview))
        else:
            result["valid"] = True
    return {**result, "template_id": template_id, "config": config}
