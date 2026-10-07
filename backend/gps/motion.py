"""
What a car can do between two GPS fixes — the one rule every GPS consumer
(the lap timer, its lap progress, the track recorder) uses to tell a glitch
from driving.
"""
import math

MAX_SPEED_MS = 120.0          # ≈ 430 km/h: faster than any car this app times
JUMP_SLACK_M = 20.0           # receive-time jitter and position noise on top


def reachable_m(dt: float) -> float:
    """The farthest a car can get in `dt` seconds, slack included."""
    return MAX_SPEED_MS * max(dt, 0.0) + JUMP_SLACK_M


def plausible_step(step_m: float, dt: float) -> bool:
    """Whether a car can have moved `step_m` metres in `dt` seconds (a jump
    farther than that is a bad fix, not driving)."""
    return math.isfinite(step_m) and step_m <= reachable_m(dt)
