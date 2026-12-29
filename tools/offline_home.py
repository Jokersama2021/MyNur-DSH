# SPDX-License-Identifier: Apache-2.0
"""Render the offline start page from this build's own classroom lesson."""

import json
import re

from projects import ID_PATTERN, RESERVED_ID_PATTERN
from tools.build_lab import script_hash
from tools.build_mcp import BundleError, _read


def _part(page, tag, label):
    """Keep the lesson's artwork and synthetic input in one place."""
    matches = re.findall(tag, page, re.DOTALL)
    if len(matches) != 1:
        raise BundleError(f"Expected one {label} in the classroom lesson.")
    return matches[0]


def render_home(lesson_html: str, version: str) -> str:
    """Use only the just-built lesson, never files selected by a student."""
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:[-+][a-zA-Z0-9.-]+)?", version):
        raise BundleError("Invalid offline version.")
    template = _read("examples/offline.html").decode("utf-8")
    mark = _part(lesson_html, r'<b class="mark">.*?</b>', "wordmark")
    scene = _part(lesson_html, r'<svg class="harbour"[^>]*>.*?</svg>', "harbour")
    raw = _part(lesson_html, r'<script type="application/json" id="values">(.*?)</script>', "signal")
    frames = json.loads(raw)
    if not isinstance(frames, list) or len(frames) != 36:
        raise BundleError("Unexpected classroom signal length.")
    scores = []
    for tick, frame in enumerate(frames, 1):
        if not isinstance(frame, dict) or frame.get("tick") != tick or "score" not in frame:
            raise BundleError("Invalid classroom signal.")
        value = frame["score"]
        if value is not None and (type(value) not in (int, float) or not 0 <= value <= 1):
            raise BundleError("Invalid classroom score.")
        scores.append(value)

    # The six-star warmup is tied to the exact samples in this lesson.
    for level, finish in ((81, 23), (83, 26), (84, None)):
        hits = [i for i, score in enumerate(scores, 1) if score is not None and score >= level / 100]
        if (finish is None and len(hits) != 5) or (finish is not None and hits[5:6] != [finish]):
            raise BundleError("Update the six-star warmup for the new classroom signal.")

    slots = {
        "__MARK__": mark, "__HARBOUR__": scene,
        "__SCORES__": json.dumps(scores, separators=(",", ":")),
        "__NAME_RULES__": json.dumps([ID_PATTERN, RESERVED_ID_PATTERN]),
    }
    if any(template.count(key) != 1 for key in (*slots, "__POLICY__")) or "__VERSION__" not in template:
        raise BundleError("Invalid offline start template.")
    for key, text in slots.items():
        template = template.replace(key, text)
    template = template.replace("__VERSION__", version)
    return template.replace("__POLICY__", script_hash(template))
