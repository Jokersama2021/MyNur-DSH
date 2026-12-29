# SPDX-License-Identifier: Apache-2.0
"""Build a standalone MyNur stdio MCP ZIP from an explicit list of public files."""

import argparse
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
from zipfile import ZipFile, ZipInfo, ZIP_STORED


ROOT = Path(__file__).absolute().parents[1]
FILES = (
    "LICENSE", "NOTICE", "server.py", "projects.py", "signals.py", "ssvep_projects.py",
    "create.py", "create_ssvep.py",
    "mynur_signal.py", "requirements-live.txt",
    "templates/lighthouse.html", "templates/racer.html",
    "examples/reader/config.json", "examples/reader/controls.py",
    "starter/README.md", "starter/controls.py", "starter/experiment.py",
    "starter/main.py", "starter/selftest.py",
    "ssvep/__init__.py", "ssvep/collection.py", "ssvep/decision.py", "ssvep/engine.py",
    "ssvep/live.py", "ssvep/paradigm.py", "ssvep/preflight.py", "ssvep/settings.py",
    "ssvep/synthetic.py", "ssvep/training.py",
)


def _configure_output():
    # Redirected Windows streams can default to a code page that cannot print
    # the output directory even after the ZIP was written successfully.
    for stream in (sys.stdout, sys.stderr):
        if stream is not None:
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def _plain(path, kind):
    info = path.lstat()
    if not kind(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f"Expected an ordinary file or directory without links: {path}")
    return info


def _read(relative):
    path = ROOT / relative
    for parent in reversed(Path(relative).parents):
        _plain(ROOT / parent, stat.S_ISDIR)
    info = _plain(path, stat.S_ISREG)
    with path.open("r", encoding="utf-8", newline=None) as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise ValueError(f"Source file changed while opening: {path}")
        # Universal newlines keep a CRLF checkout identical to the LF release.
        return stream.read().encode("utf-8")


def _version():
    package = json.loads(_read("package.json"))
    version = package.get("version") if isinstance(package, dict) else None
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][a-zA-Z0-9.-]+)?", version):
        raise ValueError("Invalid version in package.json")
    return version


def _write_bundle(output, filename, members):
    # Finish the small archive before reserving the destination. Storing the
    # original bytes makes builds independent of the installed zlib version.
    archive = io.BytesIO()
    with ZipFile(archive, "w") as bundle:
        for name, contents in sorted(members.items()):
            info = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            bundle.writestr(info, contents, compress_type=ZIP_STORED)

    directory = Path(output).absolute()
    for folder in (*reversed(directory.parents), directory):
        try:
            _plain(folder, stat.S_ISDIR)
        except FileNotFoundError:
            folder.mkdir(mode=0o700)
    destination = directory / filename
    with destination.open("xb") as stream:
        stream.write(archive.getbuffer())
    return destination


def build(output):
    version = _version()
    members = {name: _read(name) for name in FILES}
    members["README.md"] = _read("docs/mcp.md")
    return _write_bundle(output, f"MyNur-MCP-{version}.zip", members)


if __name__ == "__main__":
    _configure_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="directory for the new archive")
    args = parser.parse_args()
    try:
        print(build(args.output))
    except (OSError, ValueError) as error:
        parser.error(str(error))
