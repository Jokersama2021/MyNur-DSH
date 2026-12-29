# SPDX-License-Identifier: Apache-2.0
"""Build a standalone MyNur stdio MCP ZIP from an explicit list of public files."""

import argparse
import errno
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_STORED


ROOT = Path(__file__).absolute().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from projects import ToolError, check_windows_parts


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


class BundleError(ValueError):
    """A fixed, path-free build diagnostic suitable for the terminal."""


def _bundle_error(error):
    if isinstance(error, BundleError):
        return str(error)
    if not isinstance(error, OSError):
        return "Invalid package data. Check the source files and templates before rebuilding."
    winerror = getattr(error, "winerror", None)
    if isinstance(error, FileExistsError):
        return "Output already exists. Choose a new directory."
    if error.errno == errno.ENOSPC or winerror in (39, 112):
        return "Not enough disk space. Free space and rebuild in a new directory. Do not share this batch."
    if winerror in (32, 33) or error.errno == errno.EBUSY:
        return "A file is in use. Close the program using it and retry in a new directory."
    if isinstance(error, PermissionError) or error.errno == errno.EROFS:
        return "Check source permissions, close any open files and choose a writable local directory."
    if isinstance(error, FileNotFoundError):
        return "File or directory not found. Check the complete source package and the output drive."
    return "File I/O failed. Check the source files and rebuild in a new local directory."


def _plain(path, kind):
    info = path.lstat()
    if not kind(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise BundleError("Expected an ordinary file or directory without links. Check the source and output folders.")
    return info


def _read(relative):
    path = ROOT / relative
    for parent in reversed(Path(relative).parents):
        _plain(ROOT / parent, stat.S_ISDIR)
    info = _plain(path, stat.S_ISREG)
    with path.open("r", encoding="utf-8", newline=None) as stream:
        if not os.path.samestat(info, os.fstat(stream.fileno())):
            raise BundleError("Source file changed while opening. Retry with a stable source copy.")
        # Universal newlines keep a CRLF checkout identical to the LF release.
        return stream.read().encode("utf-8")


def _version():
    package = json.loads(_read("package.json"))
    version = package.get("version") if isinstance(package, dict) else None
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][a-zA-Z0-9.-]+)?", version):
        raise BundleError("Invalid version in package.json")
    return version


def _output_directory(output, *, fresh=False):
    directory = Path(output).absolute()
    if os.name == "nt":
        if not re.fullmatch(r"[A-Za-z]:", directory.drive):
            raise BundleError("Choose a local output directory with a drive letter.")
        try:
            # Builds also accept relative paths such as ../dist.
            check_windows_parts(part for part in directory.parts[1:] if part != os.pardir)
        except ToolError as exc:
            raise BundleError(str(exc)) from None
    for folder in (*reversed(directory.parents), directory):
        exclusive = fresh and folder == directory
        if not exclusive:
            try:
                _plain(folder, stat.S_ISDIR)
                continue
            except FileNotFoundError:
                pass
        try:
            folder.mkdir(mode=0o700)
        except FileExistsError:
            if exclusive:
                raise
            # Another builder created the common parent. Recheck it below.
        _plain(folder, stat.S_ISDIR)
    return directory


def _publish_file(destination, data):
    """Publish a complete same-directory file without replacing any existing name."""
    destination = Path(destination)
    stage = tempfile.NamedTemporaryFile(mode="wb", dir=destination.parent, prefix=".mynur-",
                                        suffix=".tmp", delete=False)
    temporary = Path(stage.name)
    identity = None
    linked = False
    try:
        with stage:
            identity = os.fstat(stage.fileno())
            if stage.write(data) != memoryview(data).nbytes:
                raise OSError(errno.EIO, "Incomplete output write")
            stage.flush()
            os.fsync(stage.fileno())
        if not os.path.samestat(identity, temporary.lstat()):
            raise BundleError("Temporary file changed. Rebuild in a new local directory.")
        if os.name == "nt":
            temporary.rename(destination)  # Windows rename refuses an existing destination.
            temporary = None
        else:
            # POSIX rename would overwrite an existing archive. Never fall back to it.
            unsupported = "Cannot publish without overwriting. Choose a local directory supporting hard links."
            try:
                os.link(temporary, destination)
                linked = True
            except NotImplementedError:
                raise BundleError(unsupported) from None
            except OSError as exc:
                if exc.errno not in (errno.EPERM, errno.ENOSYS, errno.ENOTSUP, errno.EXDEV,
                                     getattr(errno, "EOPNOTSUPP", errno.ENOTSUP)):
                    raise
                raise BundleError(unsupported) from None
        return destination
    finally:
        if temporary is not None:
            try:
                if identity is None or os.path.samestat(identity, temporary.lstat()):
                    temporary.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                # Preserve the original failure when a write or publication failed.
                if linked:
                    raise BundleError("Output created, but the temporary file could not be removed. "
                                      "Check directory permissions before sharing.") from None


def _output_dir_arg(value):
    if not value.strip():
        raise argparse.ArgumentTypeError("Choose an output directory or use '.' for the current directory.")
    return Path(value)


def _emit_output(directory, name, data):
    """Keep stdout binary by default. Avoid shell transcoding when a folder is given."""
    if directory is None:
        sys.stdout.buffer.write(data)
    else:
        print(_publish_file(_output_directory(directory) / name, data))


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

    return _publish_file(_output_directory(output) / filename, archive.getbuffer())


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
        parser.error(_bundle_error(error))
