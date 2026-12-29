# SPDX-License-Identifier: Apache-2.0
"""Opt-in, multi-channel LSL input for the local SSVEP controller."""

from threading import Event
from time import monotonic
from typing import Iterator

import mynur_signal as signal

from .settings import normalize


def _read_step(inlet, stop, size, duration, width, indices):
    # An LSL chunk need not coincide with a controller step. Limit each pull
    # to the missing rows so the next step stays in the inlet, in order.
    deadline = monotonic() + duration + 0.05
    rows, stamps = [], []
    while len(rows) < size:
        remaining = deadline - monotonic()
        if stop.is_set() or remaining <= 0:
            return None
        needed = size - len(rows)
        chunk, times = inlet.pull_chunk(timeout=min(0.05, remaining), max_samples=needed)
        if (not isinstance(chunk, (list, tuple)) or not isinstance(times, (list, tuple))
                or len(chunk) != len(times) or len(chunk) > needed):
            return None
        for row in chunk:
            if not isinstance(row, (list, tuple)) or len(row) != width:
                return None
            selected = [row[i] for i in indices]
            if not all(map(signal._finite, selected)):
                return None
            rows.append(selected)
        stamps.extend(times)
    return rows, stamps


def _continuous(stamps, rate, previous):
    """Reject missing or duplicate rows, including across step boundaries."""
    if not all(map(signal._finite, stamps)):
        return False
    # Interpolating packet timestamps can accumulate several clock ticks.
    # Bound the total rounding allowance on adjacent samples to one microsecond.
    low, high = 0.5 / rate - 1e-6, 1.5 / rate + 1e-6
    for stamp in stamps:
        if previous is not None and not low <= stamp - previous <= high:
            return False
        previous = stamp
    # Individually plausible intervals must also match the declared rate.
    span = (len(stamps) - 1) / rate
    return signal._within_interval(stamps[-1], stamps[0], 0.99 * span, 1.01 * span)


def live_steps(
    config, source_id: str, *, stop: Event | None = None, trial: bool = False,
) -> Iterator[list[list[float]] | None]:
    """Yield complete steps of EEG samples in µV, in configured channel order.

    Pass each result, including None on a gap, directly to Controller.push().
    For trial collection, reject batches beginning before this subscription
    was requested, including samples buffered at a sender.
    Set stop or close the iterator to unsubscribe. A lost outlet ends the
    iterator after a final None. Selecting another source requires a new call.
    """
    cfg = normalize(config)
    if not isinstance(source_id, str) or not source_id.strip() or "\0" in source_id:
        raise ValueError("Specify the exact LSL source ID.")
    stop = stop if stop is not None else Event()
    if stop.is_set():
        return
    rate, duration = cfg["sample_rate_hz"], cfg["step_s"]
    size = round(rate * duration)
    lsl = signal._pylsl()
    not_before = (lsl.local_clock(), signal.time()) if trial else None
    source = signal._resolve_source(lsl, source_id, stop)
    if source is None:
        return
    if source.nominal_srate() != rate:
        raise ValueError("The source sample rate must match sample_rate_hz.")
    with signal._connect(lsl, source, 0.5) as (inlet, info, columns):
        if stop.is_set():
            return
        if info.nominal_srate() != rate or info.channel_count() != source.channel_count():
            raise ValueError("The source sample rate or channel count changed.")
        if any(label not in columns for label in cfg["channels"]):
            raise ValueError("Select exact, unique EEG labels in microvolts.")
        indices = [columns[label] for label in cfg["channels"]]
        width = info.channel_count()
        if not signal._synchronize(inlet, stop):
            return
        inlet.open_stream(timeout=0.5)
        previous = wall_clock = None
        while not stop.is_set():
            candidate = None
            try:
                block = _read_step(inlet, stop, size, duration, width, indices)
                if block is not None and not stop.is_set():
                    rows, stamps = block
                    if _continuous(stamps, rate, previous):
                        _, candidate = signal._clock_now(
                            lsl, inlet, stamps, wall_clock, not_before=not_before,
                        )
            except RuntimeError:
                break
            if stop.is_set():
                return
            if candidate is None:
                # Reset continuity but never let the same inlet change timebase.
                previous = None
                yield None
            else:
                previous, wall_clock = stamps[-1], candidate
                yield rows
    if not stop.is_set():
        yield None
