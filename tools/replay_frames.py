# SPDX-License-Identifier: Apache-2.0
"""Export a synthetic replay as UTF-8 JSON or HTML on stdout or use --output-dir.

By default frame i is the original main.py --jsonl object. Its window ends at
(i + 1) * config["step_s"] seconds, including gaps. The scores array follows
config["frequencies_hz"] and config["commands"] in the same order.
"""

import argparse
import json
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]


def build_replay():
    from examples.reader.controls import PAGES, START_PAGE, TITLE
    from ssvep.settings import load_config, normalize
    from ssvep.synthetic import run_demo

    version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    reader = ROOT / "examples" / "reader" / "config.json"
    presets = {"grid": normalize({}), "reader": load_config(reader.read_text(encoding="utf-8"))}
    templates = {}
    for name, config in presets.items():
        scenarios = {key: run_demo(config, key) for key in ("sequence", "dropout", "ambiguous", "idle")}
        templates[name] = {"config": config, "scenarios": scenarios}
    templates["reader"]["book"] = {"title": TITLE, "pages": PAGES, "start": START_PAGE}
    return {"schema": 1, "version": version, "origin": "synthetic", "templates": templates}


def _portable_scores(frame, config):
    """Remove platform-dependent last digits from an already decided demo."""
    from ssvep.decision import confidence_gate

    original = frame["scores"]
    if not original:
        return
    scores = [round(value, 10) for value in original]
    best, second = sorted(scores, reverse=True)[:2]
    accepted, margin = confidence_gate(best, second, config)
    # Never publish a replay whose displayed evidence contradicts its action.
    if (accepted != (frame["candidate"] is not None)
            or (best >= config["min_score"]) != (frame["score"] >= config["min_score"])
            or [v == best for v in scores] != [v == frame["score"] for v in original]):
        raise ValueError("Rounding would change a synthetic replay decision")
    frame.update(scores=scores, score=best, margin=margin)


def render_replay(*, html=False, portable=False):
    replay = build_replay()
    if portable:
        for template in replay["templates"].values():
            for frames in template["scenarios"].values():
                for frame in frames:
                    _portable_scores(frame, template["config"])
    payload = json.dumps(replay, allow_nan=False, separators=(",", ":"))
    if html:
        from tools.build_lab import with_lesson_return, with_range_touch

        template = (ROOT / "examples" / "replay.html").read_text(encoding="utf-8")
        template = with_range_touch(with_lesson_return(template))
        key = "__MYNUR_REPLAY__"
        if template.count(key) != 1:
            raise ValueError("expected one replay placeholder")
        payload = template.replace(key, payload.replace("<", r"\u003c"))
    return (payload.rstrip("\n") + "\n").encode("utf-8")


if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(ROOT))
    from projects import ToolError
    from tools.build_mcp import _bundle_error, _configure_output, _emit_output, _output_dir_arg

    _configure_output()
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--html", action="store_true", help="emit the interactive, self-contained offline player")
    cli.add_argument("--portable", action="store_true", help="use classroom precision for synthetic replay scores")
    cli.add_argument("--output-dir", type=_output_dir_arg, metavar="DIRECTORY",
                     help="write replay.json or Replay.html (--html) without overwriting and print its path")
    args = cli.parse_args()
    try:
        data = render_replay(html=args.html, portable=args.portable)
        _emit_output(args.output_dir, "Replay.html" if args.html else "replay.json", data)
    except (OSError, ValueError, ToolError) as error:
        cli.error(_bundle_error(error))
