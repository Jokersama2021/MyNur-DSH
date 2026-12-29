# SPDX-License-Identifier: Apache-2.0
"""Control a virtual status lamp. Run without options for an instant offline demo.

For live input, choose --source-id ID --channel CH1 from mynur_signal.py --list.
The level reflects signal amplitude only. No physical device is controlled.
"""

import argparse
from contextlib import closing
from itertools import islice
from pathlib import Path
import sys


def _level(value):
    return type(value) in (int, float) and 0 <= value <= 1


def run_control(stream, adjust, reset, *, turn_on=0.80, turn_off=0.65):
    """Call adjust(level) while lit and reset() to clear the component.

    Pass one stream of MyNur frames. Keep both callbacks short and make reset
    safe to repeat. A gap requires five fresh frames before the lamp can light.
    """
    if not (_level(turn_off) and _level(turn_on) and turn_off < turn_on):
        raise ValueError("Expected 0 <= turn_off < turn_on <= 1.")
    previous = streak = 0
    lit = False
    try:
        reset()
        for item in stream:
            frame = item if isinstance(item, dict) else {}
            tick, valid = frame.get("tick"), frame.get("valid")
            state, score = frame.get("state"), frame.get("score")
            fresh = type(tick) is int and tick > previous
            if not fresh or tick != previous + 1:
                streak = 0
            previous = tick if type(tick) is int and tick > 0 else 0

            # The component may have missed frames even when the source is ready.
            if fresh and type(valid) is int and (
                (state == "warming" and 1 <= valid < 5 and score is None)
                or (state == "ready" and valid == 5 and _level(score))
            ):
                streak = min(streak + 1, valid)
            else:
                streak = 0

            # Two thresholds keep the lamp steady near its switch-on level.
            if streak < 5 or score <= turn_off:
                lit = False
                reset()
            elif lit or score >= turn_on:
                lit = True
                adjust(score)
    finally:
        reset()


class TerminalLamp:
    """Replace these two methods with updates to a component in your app."""

    def __init__(self):
        self.brightness = None

    def adjust(self, level):
        brightness = round(100 * level)
        if brightness != self.brightness:
            self.brightness = brightness
            print(f"Lamp ON  {brightness}%" if brightness else "Lamp OFF", flush=True)

    def reset(self):
        self.adjust(0)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source-id", help="exact MyNur source ID")
    parser.add_argument("--channel", help="exact EEG label")
    parser.add_argument("--ticks", type=int, help="stop after this many frames or use Ctrl+C")
    args = parser.parse_args(argv)
    live = args.source_id is not None or args.channel is not None
    if live and not all(value and value.strip() for value in (args.source_id, args.channel)):
        parser.error("Specify --source-id and --channel together or omit both.")
    if args.ticks is not None and args.ticks < 1:
        parser.error("--ticks must be positive.")
    lamp = TerminalLamp()

    def show(stream):
        run_control(islice(stream, args.ticks), lamp.adjust, lamp.reset)

    try:
        if live:
            from mynur_signal import frames
            with closing(frames(args.source_id, args.channel)) as stream:
                show(stream)
        else:
            from signals import timeline
            print("Synthetic lamp demo (instant playback)")
            show(timeline("mixed"))
    except KeyboardInterrupt:
        return
    except (OSError, RuntimeError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    main()
