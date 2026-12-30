# SPDX-License-Identifier: Apache-2.0
"""Build the student and teacher kits, optionally including the offline workspace."""

import argparse
import gzip
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile, ZipInfo
import zlib


ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from projects import ToolError, _read_regular
from tools import build_classroom, build_offline
from tools.build_mcp import (
    BundleError, _bundle_error, _configure_output, _output_directory,
    _plain, _publish_file, _version,
)


# The printed examples, screenshots and two saved games document this exact lesson.
BASE = "82f3514d"
VERSION = "0.3.3-rc.1"
PLUGIN = f"dsh-mynur-{VERSION}.tgz"
PLUGIN_SHA256 = "2c3a1cd56eb1caa2200e0a6b36be55b1e96b08d99700f6cf6b0fe20c079f5d69"
PLUGIN_LIMIT = 8 * 1024 * 1024
PLUGIN_ERROR = "This plugin differs from the checked course package. Omit --plugin for handouts."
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


def _pack_plugin():
    """Run npm only on private copies of the public package files."""
    npm = shutil.which("npm")
    if not npm:
        raise BundleError("Packing the checked plugin requires npm. Omit the plugin for handouts.")
    manifest = json.loads(_read_regular(ROOT / "package.json", PLUGIN_LIMIT))
    files = manifest.get("files") if isinstance(manifest, dict) else None
    if not isinstance(files, list) or not all(isinstance(item, str) and item for item in files):
        raise BundleError("Expected the plugin file list in package.json.")
    # npm includes these two files even though they are not in package.json's files list.
    patterns = [*files, "package.json", "README.md"]
    with TemporaryDirectory(prefix="mynur-plugin-") as folder:
        stage = Path(folder).resolve()
        for pattern in patterns:
            if Path(pattern).anchor or ".." in Path(pattern).parts:
                raise BundleError("Expected a relative package file pattern.")
            for source in ROOT.glob(pattern):
                relative = source.relative_to(ROOT)
                for parent in reversed(relative.parents):
                    _plain(ROOT / parent, stat.S_ISDIR)
                target = stage / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(_read_regular(source, PLUGIN_LIMIT))
                # npm preserves 0600 on POSIX. Never chmod a checkout or change the process umask.
                target.chmod(0o644)
        try:
            subprocess.run(
                [npm, "pack", "--offline", "--ignore-scripts", "--silent", "--pack-destination=."],
                cwd=stage, check=True, timeout=60, stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError):
            raise BundleError("Offline npm pack failed. Check npm or build just the handouts.") from None
        package = _read_regular(stage / PLUGIN, PLUGIN_LIMIT)
    if sha256(package).hexdigest() != PLUGIN_SHA256:
        raise BundleError("The rebuilt plugin differs from the checked package. "
                          "Check the lesson source and npm version.")
    return package


def _only_read_modes_differ(supplied, checked):
    """Compare to the pinned tar, without extracting or following any supplied paths."""
    expected = gzip.decompress(checked)
    decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
    try:
        actual = bytearray(decoder.decompress(supplied, len(expected) + 1))
        if not decoder.eof or decoder.unused_data or len(actual) != len(expected):
            return False
        changed = False
        # Only the verified package supplies offsets. A tar mode change also changes
        # the header checksum. Compare every other byte, including names and padding.
        with tarfile.open(fileobj=BytesIO(expected), mode="r:") as archive:
            for member in archive:
                offset = member.offset
                header = bytes(actual[offset:offset + tarfile.BLOCKSIZE])
                info = tarfile.TarInfo.frombuf(header, "utf-8", "strict")
                if info.mode == member.mode:
                    continue
                if member.mode != 0o644 or info.mode not in (0o600, 0o604, 0o640):
                    return False
                for start, end in ((100, 108), (148, 156)):
                    actual[offset + start:offset + end] = expected[offset + start:offset + end]
                changed = True
        return changed and actual == expected
    except (tarfile.TarError, UnicodeError, zlib.error):
        return False


def _checked_plugin(path):
    package = _read_regular(Path(path), PLUGIN_LIMIT)
    if sha256(package).hexdigest() == PLUGIN_SHA256:
        return package
    if package.startswith(b"\x1f\x8b"):
        checked = _pack_plugin()
        if _only_read_modes_differ(package, checked):
            return checked
    raise BundleError(PLUGIN_ERROR)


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


def build(output, plugin=None, *, unpack=False, pack_plugin=False):
    """Return only ZIP paths. Optionally place ready-to-open pages beside them."""
    if _version() != VERSION:
        raise BundleError("Use the lesson source revision documented in teaching/README.md.")
    if pack_plugin and plugin is not None:
        raise BundleError("Choose either --pack-plugin or --plugin.")
    package = _pack_plugin() if pack_plugin else None
    if plugin is not None:
        package = _checked_plugin(plugin)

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
    plugins = parser.add_mutually_exclusive_group()
    plugins.add_argument("--plugin", help=f"checked {PLUGIN} for the optional workspace")
    plugins.add_argument("--pack-plugin", action="store_true", help="build the workspace with offline npm pack")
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
        for path in build(args.output, args.plugin, unpack=args.unpack, pack_plugin=args.pack_plugin):
            print(path.name, sha256(path.read_bytes()).hexdigest())
        if args.unpack:
            print("Open these files in the output folder / 请在输出目录中打开")
            print("Students: Student/00-Open.html")
            print("Teachers: Teacher/Start-Teacher.html")
            if args.plugin or args.pack_plugin:
                print("Workspace: 00-Start.html")
    except (OSError, ValueError, BadZipFile, ToolError) as error:
        parser.error(_bundle_error(error))
