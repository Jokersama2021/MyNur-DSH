# SPDX-License-Identifier: Apache-2.0
"""Create and check a standalone SSVEP project with no host, network or device."""

from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from projects import CreationParser, ToolError, parse_json, creation_root, project_io_message, _read_regular
    from ssvep.settings import load_config
    from ssvep_projects import PRESETS, run_ssvep_tool
except (ImportError, SyntaxError, OSError):
    if __name__ != "__main__":
        raise
    if sys.stderr is not None:
        sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit("创建工具文件不完整或版本不一致，请将整包解压到新目录后重试。") from None


def _overrides(data):
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise ToolError("invalid_config", "无法解码 --config 配置文件。请将文件另存为 UTF-8。") from None
    try:
        return parse_json(text.removeprefix("\ufeff"))
    except (ValueError, RecursionError):
        # The project loader reports safe field names and positions. Use it
        # only for diagnostics: its grid defaults would override reader settings.
        try:
            load_config(text)
        except ValueError as exc:
            raise ToolError("invalid_config", str(exc)) from None
        raise ToolError("invalid_config", "请检查 --config 文件的 JSON 格式。") from None


def main():
    parser = CreationParser(description=__doc__)
    if sys.stdout is None:
        parser.fail("请在终端用 python.exe 运行，以便显示新作品的保存位置。")
    parser.add_argument("project_id", help="new folder name, e.g. compass")
    parser.add_argument("--preset", choices=PRESETS, default="grid")
    parser.add_argument("--config", type=Path, help="UTF-8 JSON parameter overrides")
    parser.add_argument("--output-root",
                        help="Parent directory, e.g. ./games. MYNUR_HARNESS_OUTPUT requires an absolute path.")
    args = parser.parse_args()
    project = {"project_id": args.project_id}
    try:
        root = creation_root(args.output_root)
        options = {}
        if args.config is not None:
            try:
                data = _read_regular(args.config, 16 * 1024, installed=True)
            except OSError as exc:
                parser.fail("无法读取 --config 配置文件。" + project_io_message(exc, reading_config=True))
            options = _overrides(data)
        run_ssvep_tool(root, "create_ssvep_project", {
            **project, "config": options, "preset": args.preset,
        })
        checked = run_ssvep_tool(root, "validate_ssvep_project", project)
    except ToolError as exc:
        parser.fail(str(exc))
    except OSError as exc:
        parser.fail(project_io_message(exc))
    print(root / checked["entry"])


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.reconfigure(encoding="utf-8")
    main()
