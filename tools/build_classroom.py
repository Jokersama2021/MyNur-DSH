# SPDX-License-Identifier: Apache-2.0
"""Build the offline classroom kit or a student copy without the teacher guide."""

import argparse
import json
from pathlib import Path
import sys


ROOT = Path(__file__).absolute().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from tools.build_lab import build_lab, script_hash
from tools.build_mcp import _configure_output, _read, _version, _write_bundle
from tools.replay_frames import render_replay


def lesson():
    from signals import timeline

    template = _read("examples/lesson.html").decode("utf-8")
    if template.count("<!-- POLICY -->") != 1 or template.count("__MIXED__") != 1:
        raise ValueError("Expected one policy and one set of scores")
    frames = timeline("mixed")
    # The prompts refer to specific moments. Fail if a signal change invalidates them.
    hits = {n: [f["tick"] for f in frames if f["score"] is not None and f["score"] >= n / 100]
            for n in (81, 82, 84, 85, 86)}
    if not (len(frames) == 36 and len(hits[85]) == 4 and not hits[86]
            and hits[84][4:5] == [26] and frames[25]["score"] == .84
            and hits[81][4:5] == [22] and hits[82][4:5] == [23] and frames[21]["score"] == .818
            and frames[13]["score"] == .486 and frames[14]["state"] == "dropout"
            and frames[14]["score"] is None and max(f["score"] or 0 for f in frames) == .852):
        raise ValueError("Update the classroom questions for the current mixed signal.")
    data = json.dumps(frames, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    policy = (f'<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
              f"script-src {script_hash(template)}; style-src 'unsafe-inline'; "
              "base-uri 'none'; form-action 'none'\">")
    return template.replace("<!-- POLICY -->", policy).replace("__MIXED__", data).encode("utf-8")


def build(output, *, students=False):
    version = _version()
    members = {
        "00-Start.html": lesson(),
        "Lab.html": build_lab().encode("utf-8"),
        "Replay.html": render_replay(html=True, portable=True),
        "LICENSE": _read("LICENSE"),
        "NOTICE": _read("NOTICE"),
    }
    if not students:
        members["Teacher.txt"] = _read("examples/teacher.txt")
    edition = "Students" if students else "Classroom"
    return _write_bundle(output, f"MyNur-{edition}-{version}.zip", members)


if __name__ == "__main__":
    _configure_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="directory for the new archive")
    parser.add_argument("--students", action="store_true", help="omit Teacher.txt from the ZIP for students")
    args = parser.parse_args()
    try:
        print(build(args.output, students=args.students))
    except (OSError, ValueError) as error:
        parser.error(str(error))
