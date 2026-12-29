# SPDX-License-Identifier: Apache-2.0
"""Windowed SSVEP canonical correlations, using only the standard library.

Each channel and reference is projected off the constant and linear terms.
The singular values of Qx.T @ Qy are then the canonical correlations, where
Qx and Qy span the two residual spaces. No classification or action here.
"""

import math
from functools import lru_cache
from numbers import Real
from operator import add, mul, sub

try:
    from math import sumprod as _dot  # Python 3.12+
except ImportError:
    def _dot(a, b):
        return sum(map(mul, a, b))


def _channels(rows, config, count):
    """Validate a time-major block and return fresh channel-major vectors."""
    width = len(config["channels"])
    if not isinstance(rows, (list, tuple)) or len(rows) != count:
        raise ValueError("Expected exactly one complete block of samples.")
    if any(not isinstance(row, (list, tuple)) or len(row) != width for row in rows):
        raise ValueError("Each sample must contain all configured channels.")

    # These are input guards for this demo, not physiological limits.
    stuck_at = math.ceil(0.1 * config["sample_rate_hz"])
    channels = []
    for values in zip(*rows):
        channel = []
        last = None
        repeated = 0
        for x in values:
            if type(x) is not float:
                if isinstance(x, bool) or not isinstance(x, Real):
                    raise ValueError("Expected numeric samples in microvolts.")
                try:
                    x = float(x)
                except OverflowError:
                    raise ValueError("Sample out of range.") from None
            if not -1000.0 <= x <= 1000.0:
                raise ValueError("Non-finite or excessive sample voltage.")
            repeated = repeated + 1 if x == last else 1
            if repeated >= stuck_at:
                raise ValueError("Stuck channel.")
            last = x
            channel.append(x)
        mean = math.fsum(channel) / count
        centered = [x - mean for x in channel]
        if not 1e-12 * count <= _dot(centered, centered) <= 250.0**2 * count:
            raise ValueError("Flat or excessive channel amplitude.")
        channels.append(centered)
    return channels


def validate_rows(rows, config) -> None:
    """Check one step before buffering. Input is in microvolts.

    Reject a 100 ms run of identical values, absolute values above 1000,
    and mean-centered RMS outside [1e-6, 250] in any channel.
    """
    _channels(rows, config, round(config["sample_rate_hz"] * config["step_s"]))


def _basis(vectors, time, *, signal):
    """Modified Gram-Schmidt with reorthogonalization after cancellation."""
    basis = []
    time_energy = _dot(time, time)
    for vector in vectors:
        slope = _dot(vector, time) / time_energy
        v = [x - slope * t for x, t in zip(vector, time)]
        energy = _dot(v, v)
        if signal and energy < 1e-12 * len(v):
            raise ValueError("No variation after detrending.")
        tolerance = 0.0
        for _ in range(2):
            for q in basis:
                projection = _dot(v, q)
                if abs(projection) > tolerance:
                    v = [x - projection * y for x, y in zip(v, q)]
            residual = _dot(v, v)
            if residual >= 0.5 * energy or residual <= 1e-18 * energy:
                break
            # In the corrective pass most directions are already orthogonal
            # to machine precision. Avoid rebuilding a full vector for them.
            tolerance = 1e-15 * math.sqrt(residual)
        # Discard redundant directions, including near copies of another
        # channel. Do not invert a singular sample covariance matrix.
        if residual > 1e-18 * energy:
            scale = 1.0 / math.sqrt(residual)
            basis.append([x * scale for x in v])
    if not basis:
        raise ValueError("No independent signal directions.")
    return basis


@lru_cache(maxsize=1)
def _references(rate, count, frequencies, harmonics):
    """Keep only the most recent reference bank. Never cache input data."""
    time = tuple(i - (count - 1) / 2 for i in range(count))
    references = []
    for frequency in frequencies:
        # About the window midpoint, cosines are even and sines are odd.
        # Detrending preserves this symmetry, so their spaces are orthogonal
        # and each basis only needs to store its left half.
        groups = []
        for wave, length in ((math.cos, (count + 1) // 2), (math.sin, count // 2)):
            vectors = []
            for harmonic in range(1, harmonics + 1):
                omega = math.tau * harmonic * frequency / rate
                vector = [wave(omega * t) for t in time]
                mean = math.fsum(vector) / count
                vectors.append([x - mean for x in vector])
            basis = _basis(vectors, time, signal=False)
            groups.append([v[:length] for v in basis])
        references.append(groups)
    return time, references


def _fold(vector):
    """Pair opposite samples for dot products with even and odd references."""
    left = vector[:len(vector) // 2]
    even = list(map(add, left, reversed(vector)))
    odd = list(map(sub, left, reversed(vector)))
    if len(vector) % 2:
        even.append(vector[len(left)])
    return even, odd


def _largest_eigenvalue(matrix):
    """Cyclic Jacobi diagonalization of a positive semidefinite Gram matrix."""
    n = len(matrix)
    scale = max(matrix[i][i] for i in range(n))
    if n == 1 or scale == 0:
        return scale
    # At most six rows. Full sweeps also handle tied leading eigenvalues
    # and avoid relying on a chosen starting direction.
    for _ in range(20):
        changed = False
        for i in range(n):
            for j in range(i + 1, n):
                cross = matrix[i][j]
                if abs(cross) <= 1e-15 * scale:
                    continue
                changed = True
                tau = (matrix[j][j] - matrix[i][i]) / (2 * cross)
                tangent = math.copysign(1.0, tau) / (abs(tau) + math.hypot(1, tau))
                c = 1.0 / math.hypot(1, tangent)
                s = c * tangent
                matrix[i][i] -= tangent * cross
                matrix[j][j] += tangent * cross
                matrix[i][j] = matrix[j][i] = 0.0
                for k in range(n):
                    if k != i and k != j:
                        a, b = matrix[k][i], matrix[k][j]
                        matrix[i][k] = matrix[k][i] = c * a - s * b
                        matrix[j][k] = matrix[k][j] = s * a + c * b
        if not changed:
            break
    return max(matrix[i][i] for i in range(n))


def _correlation(folded, reference):
    cosines, sines = reference
    cross = [
        [_dot(even, v) for v in cosines] + [_dot(odd, v) for v in sines]
        for even, odd in folded
    ]
    if len(cross) > len(cross[0]):
        cross = list(zip(*cross))
    gram = [[_dot(a, b) for b in cross] for a in cross]
    return min(1.0, math.sqrt(_largest_eigenvalue(gram)))


def scores(rows, config) -> list[float]:
    """Score exactly one time-major window using an already validated config.

    Each returned value is the largest canonical correlation for the
    corresponding frequency, in configuration order. Invalid input raises
    ValueError. One faulty channel invalidates the entire window.
    """
    rate = config["sample_rate_hz"]
    count = round(rate * config["window_s"])
    channels = _channels(rows, config, count)
    time, references = _references(
        rate, count, tuple(config["frequencies_hz"]), config["harmonics"]
    )
    folded = [_fold(v) for v in _basis(channels, time, signal=True)]
    return [_correlation(folded, reference) for reference in references]
