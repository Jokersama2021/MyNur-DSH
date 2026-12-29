# SPDX-License-Identifier: Apache-2.0
"""Build one offline navigation ZIP from the seven public Python-built archives."""

import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile


ROOT = Path(__file__).absolute().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from projects import ToolError, _read_regular
from tools import build_mcp
from tools.build_mcp import (
    BundleError, _bundle_error, _configure_output, _output_dir_arg, _plain, _read, _version, _write_bundle,
)


CLASSROOM = ("00-Start.html", "Lab.html", "Replay.html", "Teacher.txt", "LICENSE", "NOTICE")
EDITIONS = ("MCP", "Connect", "Classroom", "Students", "Remix", "Games", "SSVEP")


def _archives(stage, version):
    # Lab and Replay also read assets directly. Check their paths before importing
    # the builders. MCP checks the reader config and controls before Replay runs.
    for name in ("tools/build_lab.py", "tools/replay_frames.py", "tools/build_classroom.py",
                 "tools/build_connect.py", "tools/build_examples.py", "tools/offline_home.py",
                 "examples/lab.html", "examples/replay.html", "examples/lesson-return.js",
                 "examples/range-touch.js"):
        _read(name)
    build_mcp.build(stage)
    from tools import build_classroom, build_connect, build_examples

    build_connect.build(stage)
    build_classroom.build(stage)
    build_classroom.build(stage, students=True)
    build_classroom.build_remix(stage)
    examples = stage / "examples"
    build_examples.build(examples)  # Requires a fresh subdirectory.

    members = {}
    _plain(examples, stat.S_ISDIR)
    for edition in EDITIONS:
        name = f"MyNur-{edition}-{version}.zip"
        path = (examples if edition in ("Games", "SSVEP") else stage) / name
        size = _plain(path, stat.S_ISREG).st_size
        members[name] = _read_regular(path, size)
    return members


def build(output):
    version = _version()
    with TemporaryDirectory(prefix="mynur-offline-") as folder:
        members = _archives(Path(folder).resolve(), version)

    from tools.offline_home import render_home

    with ZipFile(BytesIO(members[f"MyNur-Classroom-{version}.zip"])) as classroom:
        if sorted(classroom.namelist()) != sorted(CLASSROOM):
            raise BundleError("Unexpected Classroom contents. Check the source version.")
        for name in CLASSROOM:
            members[f"Classroom/{name}"] = classroom.read(name)

    lesson = members["Classroom/00-Start.html"].decode("utf-8")
    members["从这里开始.html"] = render_home(lesson, version).encode("utf-8")
    members["SHA256SUMS.txt"] = "".join(
        f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(members.items())
    ).encode("utf-8")
    return _write_bundle(output, f"MyNur-Offline-{version}.zip", members)


if __name__ == "__main__":
    _configure_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=_output_dir_arg, help="directory for the new archive")
    args = parser.parse_args()
    try:
        print(build(args.output))
    except (OSError, ValueError, BadZipFile, ToolError) as error:
        parser.error(_bundle_error(error))
