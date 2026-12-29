# SPDX-License-Identifier: Apache-2.0
"""One-channel game controls for MyNur. The score measures signal amplitude only.

Use SignalConverter with your own one-second batches, or install pylsl and
liblsl for list_sources() and frames(). No raw samples leave this module.
These example thresholds have no medical or psychological interpretation.
"""

import argparse
from collections import Counter, deque
from contextlib import contextmanager
import json
import math
from numbers import Real
from threading import Event
from time import monotonic, time
from typing import Iterator, Sequence
import xml.etree.ElementTree as ET


_MAX_CLOCK_STEP = 1e-6


def _finite(value):
    if isinstance(value, bool) or not isinstance(value, Real):
        return False
    try:
        return math.isfinite(value)
    except OverflowError:
        return False


class _CorrectedTime(float):
    """Keep the original clock precision when a large offset nearly cancels it."""

    def __new__(cls, local, correction):
        now = super().__new__(cls, float(local) - float(correction))
        now.terms = (float(local), -float(correction))
        now.step = max(math.ulp(local), math.ulp(correction), math.ulp(now))
        return now


def _clock_step(value):
    return value.step if isinstance(value, _CorrectedTime) else math.ulp(value)


def _clock_terms(value):
    return value.terms if isinstance(value, _CorrectedTime) else (value,)


def _within_interval(end, start, low, high):
    """Compare a time difference with inclusive limits at the clocks' precision."""
    if not _finite(end) or not _finite(start):
        return False
    if isinstance(end, _CorrectedTime) or isinstance(start, _CorrectedTime):
        # Subtract the original readings and offsets together. Subtracting
        # two already rounded corrected clocks can lose a second clock tick.
        terms = (*_clock_terms(end), *(-v for v in _clock_terms(start)))
        resolution = math.fsum(math.ulp(v) for v in terms)
        if resolution >= _MAX_CLOCK_STEP:
            # The joint rounding interval is as wide as a microsecond.
            # Require the reported decimal readings to agree without slack.
            from fractions import Fraction
            exact = sum(Fraction(str(v)) for v in terms)
            return Fraction(str(low)) <= exact and (high == math.inf or exact <= Fraction(str(high)))
        delta = math.fsum(terms)
        if low <= delta <= high:
            return True
        # Each original reading and the limit may be rounded by half an
        # ulp. Sum the residual directly to avoid rounding delta a second time.
        limit = low if delta < low else high
        budget = 0.5 * (resolution + math.ulp(limit))
        return abs(math.fsum((*terms, -limit))) <= budget
    # At Unix epochs, subtracting two rounded readings can put an exact
    # 200 ms interval just above .2. Allow one clock step, at most 1 µs.
    tolerance = min(_MAX_CLOCK_STEP, max(_clock_step(end), _clock_step(start), math.ulp(1.0)))
    return low - tolerance <= end - start <= high + tolerance


def _fresh(now, stamp):
    return _within_interval(now, stamp, -0.02, 0.2)


class SignalConverter:
    """Convert one channel in microvolts to one frame per one-second update.

    Subtract the mean of each batch and compute its RMS. Average the last
    five consecutive good RMS values, divide by 50 µV and clip at 1. Choose
    the game's activation threshold separately. Movement can affect the score.
    """

    def __init__(self, rate_hz: float):
        if not _finite(rate_hz) or not 2 <= rate_hz <= 4096:
            raise ValueError("Expected a sample rate between 2 and 4096 Hz.")
        self.rate_hz = float(rate_hz)
        self._history = deque(maxlen=5)
        self._tick = 0
        self._last = None
        self._previous_now = None

    def _frame(self, state, score=None):
        if state in ("dropout", "poor_quality"):
            self._history.clear()
            self._last = self._previous_now = None
        return dict(tick=self._tick, state=state, valid=len(self._history), score=score)

    def _continuous(self, times, now):
        rate = self.rate_hz
        if not 85 * rate <= 100 * len(times) <= 115 * rate:
            return False
        if not _fresh(now, times[-1]):
            return False
        if not _within_interval(times[-1], times[0], 0.85 - 1 / rate, 1.15 - 1 / rate):
            return False
        if self._previous_now is not None and not _within_interval(now, self._previous_now, 0.98, 1.2):
            return False
        previous = self._last
        max_gap = max(0.05, 2.5 / rate)
        for stamp in times:
            if previous is not None and (not _within_interval(stamp, previous, 0, max_gap)
                                         or stamp <= previous):
                return False
            previous = stamp
        return True

    def update(
        self, samples_uv: Sequence[float] | None, timestamps: Sequence[float] | None, *, now: float | None,
    ) -> dict:
        """Supply one chronological second, including empty batches during gaps.

        Timestamps and now use the same clock in seconds. Pass now=None if
        its value is unavailable. Missing, stale or discontinuous samples
        reset the full five-window history.
        """
        self._tick += 1
        if samples_uv is None or timestamps is None:
            return self._frame("dropout")
        if len(samples_uv) != len(timestamps) or not self._continuous(timestamps, now):
            return self._frame("dropout")
        if any(not _finite(x) or abs(x) > 1_000_000 for x in samples_uv):
            return self._frame("poor_quality")
        average = math.fsum(samples_uv) / len(samples_uv)
        centered = [float(x) - average for x in samples_uv]
        rms = math.sqrt(math.fsum(x * x for x in centered) / len(centered))
        # Reject flat lines, excessive amplitude and isolated spikes.
        if not 0.1 <= rms <= 250 or max(map(abs, centered)) > 1000:
            return self._frame("poor_quality")
        self._last, self._previous_now = timestamps[-1], now
        self._history.append(rms)
        if len(self._history) < 5:
            return self._frame("warming")
        score = min(1.0, math.fsum(self._history) / (5 * 50))
        return self._frame("ready", round(score, 6))


def _pylsl():
    try:
        import pylsl
    except (ImportError, RuntimeError, OSError):
        raise RuntimeError("Live input requires pylsl and a loadable liblsl library.") from None
    return pylsl


def _supported(info):
    name, source_id = info.name(), info.source_id()
    if not name.strip() or not source_id.strip():
        return False
    if name not in ("MyNur EEG", "EEG_Stream"):
        prefix = "mynur-studio-"
        if not source_id.startswith(prefix) or not source_id[len(prefix):].strip():
            return False
    return (
        info.type().upper() == "EEG"
        # Discovery counts all columns. Confirm their types from the full XML below.
        and 1 <= info.channel_count() <= 64 + 12 + 1
        and 2 <= info.nominal_srate() <= 4096
    )


def _resolve_source(lsl, source_id, stop):
    """Resolve one exact source, allowing time for duplicate IDs to arrive."""
    if stop.is_set():
        return None
    # KnownPeers discovery can start around 500 ms. Wait as long as
    # list_sources() does by default, so a second outlet can reply.
    matches = lsl.resolve_byprop("source_id", source_id, minimum=2, timeout=1.0)
    if stop.is_set():
        return None
    if len(matches) != 1 or matches[0].source_id() != source_id or not _supported(matches[0]):
        raise ValueError("Expected exactly one matching MyNur EEG source.")
    return matches[0]


def _synchronize(inlet, stop):
    """Obtain an initial offset before subscribing, or return False on cancellation."""
    for _ in range(8):
        if stop.is_set():
            return False
        try:
            if _finite(inlet.time_correction(timeout=0.2)):
                return not stop.is_set()
        except RuntimeError:
            continue
    if stop.is_set():
        return False
    raise RuntimeError("Could not synchronize with the selected LSL source.")


def _clock_now(lsl, inlet, stamps, wall_clock=None, *, timeout=0.2, not_before=None):
    """Return (now, use_unix_clock) for a fresh tail, otherwise (None, None).

    Keep the proposed clock only after validating the entire batch. Once a
    clock is chosen for an inlet, keep passing it even after a dropout.
    """
    # Offset estimation can block. Both readings must include that elapsed time.
    correction = inlet.time_correction(timeout=timeout)
    local_now = lsl.local_clock()
    wall_now = time()
    if (stamps is None or not len(stamps) or not _finite(stamps[-1])
            or not _finite(correction) or not _finite(local_now) or not _finite(wall_now)):
        return None, None
    local_now = _CorrectedTime(local_now, correction)
    last = stamps[-1]
    if wall_clock is None:
        # Studio may send Unix seconds. Never compute an offset from a sample
        # itself, which would make stale data look current.
        wall_clock = abs(wall_now - last) < abs(local_now - last)
    now = wall_now if wall_clock else local_now
    # If the original clock cannot resolve a microsecond, cancellation can
    # make even an invalid first batch look fresh. Unix time is independent.
    if (not wall_clock and local_now.step > _MAX_CLOCK_STEP) or not _fresh(now, last):
        return None, None
    if not_before is not None:
        # The tail can be fresh even if the packet began before this trial.
        # Use the same clock and the same offset as the freshness check.
        local_start, wall_start = not_before
        start = wall_start if wall_clock else _CorrectedTime(local_start, correction)
        if _clock_step(start) > _MAX_CLOCK_STEP or not _within_interval(stamps[0], start, 0, math.inf):
            return None, None
    return now, wall_clock


def _metadata_text(node, path):
    # A channel has one physical meaning. Never choose between competing
    # declarations by their order in the XML document.
    fields = node.findall(path)
    if len(fields) > 1 or (fields and len(fields[0])):
        raise ValueError("Ambiguous LSL channel description.")
    return (fields[0].text or "").strip() if fields else ""


def _channels(info):
    """Keep original column indices, including any intervening auxiliary channels."""
    try:
        metadata = ET.fromstring(info.as_xml())
    except ET.ParseError:
        raise ValueError("Invalid LSL channel description.") from None
    # The legacy name is generic. Older outlets may omit the manufacturer,
    # but a different declared manufacturer should never match by name alone.
    maker = _metadata_text(metadata, "./desc/manufacturer").casefold()
    if info.name() == "EEG_Stream" and maker and maker != "eeg_stdio":
        raise ValueError("The generic EEG stream declares a different manufacturer.")
    nodes = metadata.findall("./desc/channels/channel")
    if len(nodes) != info.channel_count():
        raise ValueError("Missing or incomplete LSL channel description.")
    kinds = [_metadata_text(node, "type").upper() for node in nodes]
    if len(nodes) > 64:
        declared = Counter(kinds)
        if (declared.keys() - {"EEG", "IMU", "TRIGGER"} or declared["EEG"] > 64
                or declared["IMU"] > 12 or declared["TRIGGER"] > 1):
            raise ValueError("Expected up to 64 EEG channels, 12 IMU axes and one trigger.")
    labels = [_metadata_text(node, "label") for node in nodes]
    counts = Counter(labels)
    columns = {}
    for index, (node, label, kind) in enumerate(zip(nodes, labels, kinds)):
        unit = _metadata_text(node, "unit").casefold()
        if not label or counts[label] != 1 or label.upper().startswith(("TRIG", "IMU")):
            continue
        if kind == "EEG" and unit in ("uv", "μv", "microvolt", "microvolts"):
            columns[label] = index
    return columns


@contextmanager
def _connect(lsl, source, timeout):
    inlet = lsl.StreamInlet(source, max_buflen=2, recover=False)
    try:
        full = inlet.info(timeout=timeout)
        if (not _supported(full) or full.source_id() != source.source_id()
                or full.uid() != source.uid()):
            raise ValueError("LSL source changed during discovery.")
        yield inlet, full, _channels(full)
    finally:
        inlet.close_stream()


def list_sources(timeout: float = 2.0) -> list[dict]:
    """List candidate sources and selectable EEG labels without reading samples.

    EEG_Stream accepts a declared manufacturer of EEG_Stdio or an omitted
    manufacturer for older senders. A shared name cannot identify the device.
    Confirm the exact source ID in the sender before selecting it.
    """
    if not _finite(timeout) or timeout <= 0:
        raise ValueError("Discovery timeout must be positive and finite.")
    lsl = _pylsl()
    deadline = monotonic() + timeout
    sources = lsl.resolve_streams(wait_time=min(1.0, timeout / 2))
    counts = Counter(source.source_id() for source in sources)
    candidates = [s for s in sources if counts[s.source_id()] == 1 and _supported(s)]
    available = []
    for index, source in enumerate(candidates):
        remaining = deadline - monotonic()
        if remaining <= 0:
            break
        # Leave time for later candidates even when early outlets have vanished.
        budget = min(0.5, remaining / (len(candidates) - index))
        try:
            with _connect(lsl, source, budget) as (_, info, columns):
                if columns:
                    available.append(dict(name=info.name(), source_id=info.source_id(),
                                          rate_hz=info.nominal_srate(), channels=list(columns)))
        except (RuntimeError, ValueError):
            continue  # One vanished or malformed outlet should not hide the others.
    return available


def frames(source_id: str, channel: str, *, stop: Event | None = None) -> Iterator[dict]:
    """Yield at most one frame per second for an exact source ID and channel label.

    Pass a threading.Event for cancellation or close the iterator when done.
    A lost connection emits a final dropout. Reconnecting requires a new call.
    """
    if not all(isinstance(x, str) and x.strip() for x in (source_id, channel)):
        raise ValueError("Specify both source_id and channel.")
    stop = stop if stop is not None else Event()
    if stop.is_set():
        return
    lsl = _pylsl()
    source = _resolve_source(lsl, source_id, stop)
    if source is None:
        return
    with _connect(lsl, source, 0.5) as (inlet, info, columns):
        if stop.is_set():
            return
        if channel not in columns:
            raise ValueError("Choose a unique EEG channel labelled in microvolts.")
        index = columns[channel]
        width = info.channel_count()
        converter = SignalConverter(info.nominal_srate())
        if not _synchronize(inlet, stop):
            return
        inlet.open_stream(timeout=0.5)
        wall_clock = None
        delay = 1.0
        while not stop.wait(delay):
            try:
                rows, stamps = inlet.pull_chunk(
                    timeout=0.0, max_samples=math.ceil(2 * converter.rate_hz),
                )
                now, candidate = _clock_now(lsl, inlet, stamps, wall_clock)
            except RuntimeError:
                if not stop.is_set():
                    yield converter.update(None, None, now=None)
                return
            if stop.is_set():
                return
            values = [row[index] if row and len(row) == width else None for row in rows]
            frame = converter.update(values, stamps, now=now)
            if wall_clock is None and frame["valid"]:
                wall_clock = candidate
            # Include the caller's processing in this second. Start a new
            # interval after each emission so a slow caller never gets a burst.
            sent = monotonic()
            yield frame
            delay = max(0.0, 1.0 - (monotonic() - sent))


def main():
    parser = argparse.ArgumentParser(description="MyNur amplitude-based game controls")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--list", action="store_true", help="print available sources as JSON")
    mode.add_argument("--source-id", help="exact source ID from --list")
    parser.add_argument("--channel", help="exact EEG label from --list")
    args = parser.parse_args()
    if args.list and args.channel is not None:
        parser.error("--channel requires --source-id.")
    if not args.list and not args.channel:
        parser.error("--source-id requires --channel.")
    try:
        if args.list:
            print(json.dumps(list_sources(), allow_nan=False))
        else:
            for frame in frames(args.source_id, args.channel):
                print(json.dumps(frame, allow_nan=False), flush=True)
    except KeyboardInterrupt:
        return
    except (RuntimeError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
