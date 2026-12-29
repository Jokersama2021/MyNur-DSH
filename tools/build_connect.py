# SPDX-License-Identifier: Apache-2.0
"""Build the standalone MyNur Connect ZIP from the public game runtime and Lab."""

import argparse
import io
import json
from pathlib import Path
import re
import stat
import sys
from zipfile import ZIP_STORED, ZipFile, ZipInfo


ROOT = Path(__file__).absolute().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from tools.build_mcp import _plain, _read


FILES = (
    "LICENSE", "NOTICE", "connect.py", "connect_ui.py", "projects.py", "signals.py", "mynur_signal.py",
    "play_live.py", "live.js", "requirements-live.txt",
    "templates/lighthouse.html", "templates/racer.html",
)


def _lab():
    # Validate the extra build inputs, which must not be distributed separately.
    for folder, name in (("examples", "lab.html"), ("tools", "build_lab.py")):
        _plain(ROOT / folder, stat.S_ISDIR)
        _plain(ROOT / folder / name, stat.S_ISREG)
    from projects import ToolError
    from tools.build_lab import build_lab

    try:
        return build_lab().encode("utf-8")
    except ToolError as exc:
        raise ValueError(f"Cannot build MyNur Lab: {exc}") from exc


def build(output):
    package = json.loads(_read("package.json"))
    version = package.get("version") if isinstance(package, dict) else None
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][a-zA-Z0-9.-]+)?", version):
        raise ValueError("Invalid version in package.json")
    members = {name: _read(name) for name in FILES}
    members["README.md"] = _read("docs/connect.md")
    members[f"MyNur-Lab-{version}.html"] = _lab()

    # Build completely before reserving the output. Stored bytes have no zlib dependency.
    archive = io.BytesIO()
    with ZipFile(archive, "w") as bundle:
        for name, data in sorted(members.items()):
            info = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            bundle.writestr(info, data, compress_type=ZIP_STORED)

    directory = Path(output).absolute()
    for folder in (*reversed(directory.parents), directory):
        try:
            _plain(folder, stat.S_ISDIR)
        except FileNotFoundError:
            folder.mkdir(mode=0o700)
    destination = directory / f"MyNur-Connect-{version}.zip"
    with destination.open("xb") as stream:
        stream.write(archive.getbuffer())
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="directory for the new archive")
    args = parser.parse_args()
    try:
        print(build(args.output))
    except (OSError, ValueError) as error:
        parser.error(str(error))
