# SPDX-License-Identifier: Apache-2.0
"""Build the offline editor as UTF-8 HTML on stdout or write Lab.html with --output-dir."""

import argparse
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]


# The downloaded game accepts fractional thresholds through the Python API.
# In the editor, use its actual integer slider for the selected scenario.
_GAME_HINT = "'新建时将阈值降至 ' + percent(limit)"
_EDITOR_HINT = ("'门槛调至 ' + config.sliderLimits[document.getElementById('scenario').value]"
                " + '% 或更低'")


def script_hash(page):
    if page.count("<script>") != 1:
        raise ValueError("Expected one inline program")
    code = page.split("<script>", 1)[1].split("</script>", 1)[0]
    digest = b64encode(sha256(code.encode("utf-8")).digest()).decode("ascii")
    return f"'sha256-{digest}'"


def _inline(template, marker, filename):
    program = (ROOT / "examples" / filename).read_text(encoding="utf-8").rstrip()
    if not program or "</script" in program.lower():
        raise ValueError(f"Invalid classroom script: {filename}")
    return template.replace(marker, program)


def with_range_touch(template):
    """Share native slider gestures across the three offline classroom pages."""
    marker = "/* __MYNUR_RANGE_TOUCH__ */"
    if template.count(marker) != 1:
        raise ValueError("Expected one range gesture marker")
    return _inline(template, marker, "range-touch.js")


def with_lesson_return(template):
    """Inline the same optional return behavior in the editor and the player."""
    marker = "/* __MYNUR_LESSON_RETURN__ */"
    if template.count(marker) != 1:
        raise ValueError("Expected one classroom navigation marker")
    return _inline(template, marker, "lesson-return.js")


def build_lab():
    from projects import _LEVEL_PLACES, _config, _level_edits, _payload, _project_id, _template

    shell = (ROOT / "examples" / "lab.html").read_text(encoding="utf-8")
    if shell.count("__MYNUR_PROGRAMS__") != 1 or shell.count("__MYNUR_LAB__") != 1:
        raise ValueError("Expected one CSP placeholder and one data placeholder")
    shell = with_range_touch(with_lesson_return(shell))
    hashes = [script_hash(shell)]
    games = {}
    for name in ("lighthouse", "racer"):
        parts = _template(name)
        tail = parts[1].decode("utf-8")
        if tail.count(_GAME_HINT) != 1 or 'id="scenario"' not in parts[0].decode("utf-8"):
            raise ValueError(f"Unrecognized {name} preview controls")
        if any(old not in tail for old, _ in _level_edits(name)):
            raise ValueError(f"Unrecognized {name} threshold display")
        hashes.append(script_hash(tail.replace(_GAME_HINT, _EDITOR_HINT)))
        raw = _payload(_project_id("mynur-" + name), name, _config(name, {}))
        games[name] = {
            "data": json.loads(raw),
            "previewHint": [_GAME_HINT, _EDITOR_HINT],
            "levelDisplay": {"edits": _level_edits(name), "scale": 10 ** _LEVEL_PLACES[name]},
            # Keep the original HTML and its program outside the editor's markup.
            "parts": [b64encode(part).decode("ascii") for part in parts],
        }
    data = json.dumps(games, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")
    return shell.replace("__MYNUR_PROGRAMS__", " ".join(hashes)).replace("__MYNUR_LAB__", data)


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))
    from projects import ToolError
    from tools.build_mcp import _bundle_error, _configure_output, _emit_output, _output_dir_arg

    _configure_output()
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output-dir", type=_output_dir_arg, metavar="DIRECTORY",
                     help="write Lab.html without overwriting and print its path")
    args = cli.parse_args()
    try:
        data = build_lab().encode("utf-8")
        _emit_output(args.output_dir, "Lab.html", data)
    except (OSError, ValueError, ToolError) as error:
        cli.error(_bundle_error(error))
