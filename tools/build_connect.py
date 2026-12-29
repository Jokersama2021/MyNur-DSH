# SPDX-License-Identifier: Apache-2.0
"""Build the standalone MyNur Connect ZIP from the public game runtime and Lab."""

import argparse
from pathlib import Path
import stat
import sys


ROOT = Path(__file__).absolute().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from tools.build_mcp import BundleError, _bundle_error, _configure_output, _plain, _read, _version, _write_bundle


FILES = (
    "LICENSE", "NOTICE", "connect.py", "connect_ui.py", "projects.py", "signals.py", "mynur_signal.py",
    "play_live.py", "live.js", "requirements-live.txt",
    "templates/lighthouse.html", "templates/racer.html",
)


def _lab():
    # Validate the extra build inputs, which must not be distributed separately.
    for folder, name in (("examples", "lab.html"), ("examples", "lesson-return.js"),
                         ("examples", "range-touch.js"), ("tools", "build_lab.py")):
        _plain(ROOT / folder, stat.S_ISDIR)
        _plain(ROOT / folder / name, stat.S_ISREG)
    from projects import ToolError
    from tools.build_lab import build_lab

    try:
        return build_lab().encode("utf-8")
    except ToolError as exc:
        raise BundleError("Cannot build MyNur Lab. Check the game templates.") from exc


def _welcome(lab):
    text = f"""离线试玩 · 无需 Python 或设备

全部解压后，双击 {lab} 打开工坊，点「下载作品」。
双击下载的单个 HTML 即可玩。已有游戏项目？双击原件目录里的 index.html。
templates 里的 HTML 是模板，不能直接玩。

需要离线核对时，按 README.md 启动 Connect（需 Python 3.10 或以上），选游戏文件。核对后即可关闭。

Play offline · No Python or device needed

Extract the entire ZIP. Double-click {lab} and click 下载作品 (Download game).
Double-click the downloaded HTML to play, or open index.html in an existing game project.
The HTML files in templates cannot be played directly.

For an optional offline check, follow README.md to start Connect (Python 3.10+) and select the game.
You can close Connect after the check.
"""
    return text.replace("\n", "\r\n").encode("utf-8-sig")


def build(output):
    version = _version()
    lab = f"MyNur-Lab-{version}.html"
    members = {name: _read(name) for name in FILES}
    members["README.md"] = _read("docs/connect.md")
    members[lab] = _lab()
    members["00-先读我.txt"] = _welcome(lab)

    return _write_bundle(output, f"MyNur-Connect-{version}.zip", members)


if __name__ == "__main__":
    _configure_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="directory for the new archive")
    args = parser.parse_args()
    try:
        print(build(args.output))
    except (OSError, ValueError) as error:
        parser.error(_bundle_error(error))
