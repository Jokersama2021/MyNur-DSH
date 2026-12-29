# SPDX-License-Identifier: Apache-2.0
"""Create and check a standalone SSVEP project with no host, network or device."""

import argparse
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from projects import ToolError, parse_json, _read_regular
from ssvep_projects import PRESETS, run_ssvep_tool


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project_id", help="new folder name, e.g. compass")
    parser.add_argument("--preset", choices=PRESETS, default="grid")
    parser.add_argument("--config", type=Path, help="UTF-8 JSON parameter overrides")
    parser.add_argument("--output-root", type=Path, default=Path(
        os.environ.get("MYNUR_HARNESS_OUTPUT") or Path.home() / "MyNur" / "Projects"
    ))
    args = parser.parse_args()
    root = args.output_root.absolute()
    project = {"project_id": args.project_id}
    try:
        options = {}
        if args.config is not None:
            data = _read_regular(args.config, 16 * 1024, installed=True)
            options = parse_json(data.decode("utf-8-sig"))
        run_ssvep_tool(root, "create_ssvep_project", {
            **project, "config": options, "preset": args.preset,
        })
        checked = run_ssvep_tool(root, "validate_ssvep_project", project)
    except (ToolError, OSError) as exc:
        parser.error(str(exc))
    except (ValueError, RecursionError):
        parser.error("请提供没有重复键的 UTF-8 JSON 配置文件。")
    print(root / checked["entry"])


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    main()
