"""Synthetic game controls shared by offline playback and MCP simulation."""

from collections import deque

WINDOW_S = 5
STEP_S = 1
DURATION_S = 36
SCENARIOS = ("mixed", "steady", "poor_quality", "dropout")

# One invented level per second, in percent. These are not EEG measurements.
_LEVELS = (78, 84, 79, 82, 88, 92, 85, 73, 58, 46, 39, 42, 50, 66, 82, 88, 90, 86)


def timeline(scenario: str) -> list[dict]:
    """At tick t the score covers [t-5, t), only if all five packets were good."""
    if scenario not in SCENARIOS:
        raise ValueError("Unknown synthetic scenario")
    window = deque(maxlen=WINDOW_S)
    frames = []
    # Let each interruption appear before a default five-star game can finish.
    loss_start = 15 if scenario == "mixed" else 8
    for tick in range(1, DURATION_S + 1, STEP_S):
        if scenario in ("mixed", "poor_quality") and tick in (8, 9):
            window.clear()
            state = "poor_quality"
        elif scenario in ("mixed", "dropout") and tick in (loss_start, loss_start + 1):
            window.clear()
            state = "dropout"
        else:
            window.append(_LEVELS[(tick - 1) % len(_LEVELS)])
            state = "ready" if len(window) == WINDOW_S else "warming"
        score = sum(window) / (100 * WINDOW_S) if state == "ready" else None
        frames.append({"tick": tick, "state": state, "score": score, "valid": len(window)})
    return frames


def _outcome(frames, threshold, goal):
    """Count stars up to the first victory, never through the rest of the tape."""
    stars = 0
    completed_at = None
    for frame in frames:
        if frame["score"] is not None and frame["score"] >= threshold:
            stars += 1
            if stars == goal:
                completed_at = frame["tick"]
                break
    return {"stars": stars, "completed": completed_at is not None, "completed_at": completed_at}


def simulate(scenario: str, threshold: float, goal: int) -> dict:
    """Return one complete tape or compare outcomes without sending any frames."""
    result = {
        "source": "synthetic",
        "scenario": scenario,
        "window_s": WINDOW_S,
        "step_s": STEP_S,
        "duration_s": DURATION_S,
        "threshold": threshold,
        "goal": goal,
    }
    if scenario == "all":
        result["results"] = {name: _outcome(timeline(name), threshold, goal) for name in SCENARIOS}
    else:
        frames = timeline(scenario)
        result.update(_outcome(frames, threshold, goal), frames=frames)
    return result
