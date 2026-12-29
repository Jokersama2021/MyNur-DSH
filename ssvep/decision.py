# SPDX-License-Identifier: Apache-2.0
"""Turn contiguous SSVEP windows into single, confirmed command events."""

from collections import deque

from . import engine
from .settings import normalize


def _empty(state):
    return dict(state=state, command=None, candidate=None, score=None,
                margin=None, scores=[], streak=0)


class Controller:
    """Consume one step at a time. The input source must report gaps as None."""

    def __init__(self, config):
        self._config = normalize(config)
        size = round(self._config["sample_rate_hz"] * self._config["window_s"])
        self._window = deque(maxlen=size)
        self.reset()

    def _release(self):
        self._candidate = None
        self._streak = 0
        self._held = None

    def reset(self):
        """Discard all samples, pending evidence and the last held command."""
        self._window.clear()
        self._release()

    def push(self, rows) -> dict:
        """Return a command only on the first confirmed window of a new selection."""
        if rows is None:
            self.reset()
            return _empty("dropout")

        cfg = self._config
        try:
            engine.validate_rows(rows, cfg)
            # Own each row even when the source reuses a mutable receive buffer.
            self._window.extend(tuple(row) for row in rows)
            if len(self._window) < self._window.maxlen:
                return _empty("warming")
            values = engine.scores(list(self._window), cfg)
            if (not isinstance(values, (list, tuple)) or len(values) != len(cfg["commands"])
                    or any(type(x) not in (int, float) or not 0 <= x <= 1 for x in values)):
                raise ValueError("Invalid SSVEP scores")
        except (ValueError, OverflowError):
            self.reset()
            return _empty("invalid")

        scores = list(map(float, values))
        first, second = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)[:2]
        best = scores[first]
        margin = best - scores[second]
        command = None
        if best < cfg["min_score"] or margin < cfg["min_margin"]:
            # Valid samples can still contribute to the next overlapping window.
            self._release()
            state = "uncertain"
        else:
            winner = cfg["commands"][first]
            if winner != self._candidate:
                self._candidate = winner
                self._streak = 0
            needed = cfg["confirm_windows"]
            self._streak = min(needed, self._streak + 1)
            if self._streak < needed:
                state = "confirming"
            elif self._held == winner:
                state = "held"
            else:
                # A brief challenge cannot re-arm a still-held selection.
                self._held = command = winner
                state = "active"

        return dict(state=state, command=command, candidate=self._candidate, score=best,
                    margin=margin, scores=scores, streak=self._streak)
