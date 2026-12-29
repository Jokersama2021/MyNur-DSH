# SPDX-License-Identifier: Apache-2.0
"""Build the student and teacher kits, optionally including the offline workspace."""

import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo


ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from projects import ToolError, _read_regular
from tools import build_classroom, build_offline
from tools.build_mcp import (
    BundleError, _bundle_error, _configure_output, _output_directory,
    _publish_file, _version,
)


# The printed examples, screenshots and two saved games document this exact lesson.
BASE = "82f3514d"
VERSION = "0.3.3-rc.1"
PLUGIN = f"dsh-mynur-{VERSION}.tgz"
PLUGIN_SHA256 = "2c3a1cd56eb1caa2200e0a6b36be55b1e96b08d99700f6cf6b0fe20c079f5d69"
STUDENT_ZIP = f"MyNur-Student-Kit-{BASE}.zip"
TEACHER_ZIP = f"MyNur-Handouts-{BASE}.zip"
WORKSPACE_ZIP = f"MyNur-Workspace-{BASE}.zip"
STUDENT = (
    "00-Open.html", "Student-Worksheet.html", "Student-Worksheet.pdf", "预测记录单.pdf",
    "workshop83.html", "workshop84.html", "先读我 - Start here.txt",
)
TEACHER = (
    "Start-Teacher.html", "Present.html", "Guide.html", "MyNur-教师讲义.pdf",
    "Questions-zh.pdf", "Questions-en.pdf", "01-教师先读我.txt", "命令与请求.txt",
    "已有作品复核请求.txt",
)


def _asset(name):
    data = _read_regular(ROOT / "teaching" / name, 4 * 1024 * 1024)
    if name.endswith(".txt"):
        # Keep sources diffable and make downloaded notes readable in Windows editors.
        text = data.decode("utf-8-sig").replace("\r\n", "\n")
        return text.replace("\n", "\r\n").encode("utf-8-sig")
    return data


def _checksums(items):
    rows = (f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(items.items()))
    return "".join(rows).encode("utf-8")


def _archive(items):
    buf = BytesIO()
    with ZipFile(buf, "w") as output:
        for name, data in sorted(items.items()):
            info = ZipInfo(name, (2026, 12, 30, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            output.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    return buf.getvalue()


def _members(archive):
    with ZipFile(archive) as bundle:
        return {name: bundle.read(name) for name in bundle.namelist()}


def _write_pages(destination, pages):
    # Write the same in-memory members as the ZIPs, never an archive supplied by a user.
    folders = {Path(name).parent for name in pages}
    if not folders.issubset({Path("."), Path("Student"), Path("Teacher"),
                             Path("Offline"), Path("Offline/Classroom")}):
        raise BundleError("Unexpected lesson folder.")
    for folder in sorted(folders - {Path(".")}, key=lambda p: len(p.parts)):
        _output_directory(destination / folder, fresh=True)
    for name, data in pages.items():
        _publish_file(destination / name, data)


def build(output, plugin=None, *, unpack=False):
    """Return only ZIP paths. Optionally place ready-to-open pages beside them."""
    if _version() != VERSION:
        raise BundleError("Use the lesson source revision documented in teaching/README.md.")
    package = None
    if plugin is not None:
        package = _read_regular(Path(plugin), 8 * 1024 * 1024)
        if sha256(package).hexdigest() != PLUGIN_SHA256:
            raise BundleError("This plugin differs from the checked course package. Omit --plugin for handouts.")

    # Use only the named source files and freshly built public bundles. Never walk a
    # download directory or include a student's saved work in the distribution.
    with TemporaryDirectory(prefix="mynur-class-") as temp:
        stage = Path(temp).resolve()
        if package is None:
            student = _members(build_classroom.build(stage, students=True))
        else:
            offline = _members(build_offline.build(stage))
            student = _members(BytesIO(offline[f"MyNur-Students-{VERSION}.zip"]))

    if set(student) != {"00-Start.html", "Lab.html", "Replay.html", "LICENSE", "NOTICE"}:
        raise BundleError("Unexpected student materials. Check this lesson against the source.")
    student.update({name: _asset("Student/" + name) for name in STUDENT})
    student["SHA256SUMS.txt"] = _checksums(student)
    packs = {STUDENT_ZIP: _archive(student)}

    teacher = {name: _asset("Teacher/" + name) for name in TEACHER}
    teacher.update({name: student[name] for name in ("LICENSE", "NOTICE")})
    teacher[STUDENT_ZIP] = packs[STUDENT_ZIP]
    teacher["SHA256SUMS.txt"] = _checksums(teacher)
    packs[TEACHER_ZIP] = _archive(teacher)

    sections = {"Student": student, "Teacher": teacher}
    if package is not None:
        # Retain the upstream manifest unchanged. The outer manifest also covers
        # the DSH plugin, the local setup guide and the complete classroom.
        offline[PLUGIN] = package
        offline["本机接入.txt"] = _asset("Offline/本机接入.txt")
        sections["Offline"] = offline

    workspace = {
        f"{folder}/{name}": data
        for folder, entries in sections.items()
        for name, data in entries.items()
    }
    if package is not None:
        workspace["00-Start.html"] = _asset("00-Start.html")
        workspace["SHA256SUMS.txt"] = _checksums(workspace)
        packs[WORKSPACE_ZIP] = _archive(workspace)

    destination = _output_directory(output, fresh=True)
    if unpack:
        _write_pages(destination, workspace)
    return [_publish_file(destination / name, data) for name, data in packs.items()]


if __name__ == "__main__":
    _configure_output()
    parser = argparse.ArgumentParser(
        description=__doc__, allow_abbrev=False,
        epilog='Example: python -B teaching/build.py "dist/My Lesson" --unpack',
    )
    parser.add_argument("output", help="new local folder, created by this command")
    parser.add_argument("--plugin", help=f"checked {PLUGIN} for the optional workspace")
    parser.add_argument("--unpack", action="store_true", help="also write local pages beside the ZIPs")
    # Do not echo fragments of unquoted private paths in error reports.
    args, extra = parser.parse_known_args()
    if extra:
        parser.error('Check the options and quote paths with spaces, e.g. "dist/My Lesson".')
    if not args.output.strip():
        parser.error('Choose a folder that does not exist yet, e.g. "dist/My Lesson".')
    if args.plugin is not None and not args.plugin.strip():
        parser.error(f"Name the checked {PLUGIN} file or omit --plugin.")
    try:
        for path in build(args.output, args.plugin, unpack=args.unpack):
            print(path.name, sha256(path.read_bytes()).hexdigest())
        if args.unpack:
            print("Open these files in the output folder / 请在输出目录中打开")
            print("Students: Student/00-Open.html")
            print("Teachers: Teacher/Start-Teacher.html")
            if args.plugin:
                print("Workspace: 00-Start.html")
    except (OSError, ValueError, BadZipFile, ToolError) as error:
        parser.error(_bundle_error(error))
