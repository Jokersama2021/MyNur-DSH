# SPDX-License-Identifier: Apache-2.0
"""Create and validate an offline MyNur project without an AI host or account."""

from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    from projects import CreationParser, TITLES, PALETTES, ToolError, creation_root, project_io_message, run_tool
except (ImportError, SyntaxError, OSError):
    if __name__ != "__main__":
        raise
    if sys.stderr is not None:
        sys.stderr.reconfigure(encoding="utf-8")
    raise SystemExit("创建工具文件不完整或版本不一致，请将整包解压到新目录后重试。") from None


def main():
    parser = CreationParser(description=__doc__)
    if sys.stdout is None:
        parser.fail("请在终端用 python.exe 运行，以便显示新作品的保存位置。")
    parser.add_argument("project_id", help="lowercase project folder name, e.g. harbor")
    parser.add_argument("--template", choices=TITLES, default="lighthouse")
    parser.add_argument("--output-root",
                        help="Parent directory, e.g. ./games. MYNUR_HARNESS_OUTPUT requires an absolute path.")
    parser.add_argument("--title")
    parser.add_argument("--threshold", type=float, help="activation level from 0 to 1")
    parser.add_argument("--goal", type=int, help="stars to collect, from 1 to 20")
    parser.add_argument("--palette", choices=PALETTES)
    args = parser.parse_args()
    config = {key: value for key, value in vars(args).items()
              if key in ("title", "threshold", "goal", "palette") and value is not None}
    project = {"project_id": args.project_id}
    try:
        root = creation_root(args.output_root)
        run_tool(root, "create_project", {
            **project, "template_id": args.template, "config": config,
        })
        result = run_tool(root, "validate_project", project)
    except ToolError as exc:
        parser.fail(str(exc))
    except OSError as exc:
        parser.fail(project_io_message(exc))
    print(root / result["entry"])


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.reconfigure(encoding="utf-8")
    main()
