# SPDX-License-Identifier: Apache-2.0
"""Run python examples/level_meter.py for instant synthetic playback.

For live input only, install pylsl and liblsl, then add --source-id ID --channel CH1.
The live level reflects signal amplitude. It has no clinical interpretation.
"""

import argparse
from contextlib import closing
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mynur_signal
from signals import WINDOW_S, timeline


def set_level(tick, level):
    """Replace this body with your own UI update, e.g. player.set_opacity(level)."""
    bar = "#" * round(level * 20)
    print(f"{tick:02d}s  ready         {WINDOW_S}/{WINDOW_S}  [{bar:<20}]  control={level:.0%}", flush=True)


def run(frames, on_level=set_level):
    """Send normalized levels only after a full, uninterrupted window."""
    progress = previous = 0
    for frame in frames:
        tick, state, score = frame["tick"], frame["state"], frame["score"]
        # A missed update in your app also invalidates the local window.
        if tick != previous + 1:
            progress = 0
        previous = tick
        if state == "warming":
            progress = min(progress + 1, frame["valid"], WINDOW_S - 1)
        elif (state == "ready" and frame["valid"] == WINDOW_S
              and type(score) in (int, float) and 0 <= score <= 1):
            progress = min(progress + 1, WINDOW_S)
            if progress == WINDOW_S:
                on_level(tick, score)
                continue
            state = "warming"
        else:
            progress = 0
            if state not in ("dropout", "poor_quality"):
                state = "poor_quality"
        print(f"{tick:02d}s  {state:<13} {progress}/{WINDOW_S}  [{'':20}]", flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source-id", help="exact MyNur LSL source ID")
    parser.add_argument("--channel", help="exact channel label, e.g. CH1")
    args = parser.parse_args(argv)
    if args.source_id is None and args.channel is None:
        print("Synthetic playback (mixed)")
        run(timeline("mixed"))
        return
    if not all(value and value.strip() for value in (args.source_id, args.channel)):
        parser.error("Provide --source-id ID and --channel CH1 together or omit both.")
    try:
        with closing(mynur_signal.frames(args.source_id, args.channel)) as stream:
            run(stream)
    except KeyboardInterrupt:
        return
    except (ValueError, RuntimeError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
