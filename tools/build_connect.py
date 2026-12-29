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
    for folder, name in (("examples", "lab.html"), ("tools", "build_lab.py")):
        _plain(ROOT / folder, stat.S_ISDIR)
        _plain(ROOT / folder / name, stat.S_ISREG)
    from projects import ToolError
    from tools.build_lab import build_lab

    try:
        return build_lab().encode("utf-8")
    except ToolError as exc:
        raise BundleError("Cannot build MyNur Lab. Check the game templates.") from exc


def build(output):
    version = _version()
    members = {name: _read(name) for name in FILES}
    members["README.md"] = _read("docs/connect.md")
    members[f"MyNur-Lab-{version}.html"] = _lab()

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
