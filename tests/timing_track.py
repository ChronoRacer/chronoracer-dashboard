"""
Synthetic track and drive for the lap-timing tests (not a test module).

A 400 × 200 m rectangle driven counter-clockwise from its south-west corner:
east along the bottom straight, north, west along the top, south. Arc length
`s` runs from that corner; the start/finish gate is on the bottom straight
(s = 100), sector gate 1 on the east side (s = 500), sector gate 2 on the top
straight (s = 800) — sectors of 400, 300 and 500 m. The car's position comes
from its arc length and its arc length from piecewise-constant speeds, so
every crossing time is known exactly.
"""
import math
from typing import Iterable, Optional

from backend.timing.sample import GpsSample
from backend.tracks import geo
from backend.tracks.model import Gate, Track

ORIGIN = (52.4000, 16.9000)
PROJ = geo.LocalProjection(ORIGIN)
CORNERS = [(0.0, 0.0), (400.0, 0.0), (400.0, 200.0), (0.0, 200.0)]
LAP_M = 1200.0
SF_S, S1_S, S2_S = 100.0, 500.0, 800.0
GATE_M = 30.0


def _sides():
    return list(zip(CORNERS, CORNERS[1:] + CORNERS[:1]))


def xy_at(s: float) -> tuple[float, float]:
    """Point of the loop at arc length s (any s: the loop repeats)."""
    s %= LAP_M
    for (x0, y0), (x1, y1) in _sides():
        side = math.hypot(x1 - x0, y1 - y0)
        if s <= side:
            f = s / side
            return (x0 + f * (x1 - x0), y0 + f * (y1 - y0))
        s -= side
    return CORNERS[0]


def heading_at(s: float) -> tuple[float, float]:
    """Unit direction of forward travel at arc length s (not at a corner)."""
    s %= LAP_M
    for (x0, y0), (x1, y1) in _sides():
        side = math.hypot(x1 - x0, y1 - y0)
        if s < side:
            return ((x1 - x0) / side, (y1 - y0) / side)
        s -= side
    raise AssertionError("unreachable")


def gate_at(s: float, length: float = GATE_M) -> Gate:
    a, b = geo.gate_across(xy_at(s), heading_at(s), length)
    return Gate(PROJ.to_latlon(a), PROJ.to_latlon(b))


def centerline(step: float = 20.0) -> tuple:
    """The loop from the start/finish, every `step` metres, closed (every
    corner is a multiple of 20 m from the line, so it is the exact
    rectangle)."""
    n = int(round(LAP_M / step))
    return tuple(PROJ.to_latlon(xy_at(SF_S + i * step)) for i in range(n + 1))


def rect_track(sector_gates: Iterable[float] = (S1_S, S2_S),
               centerline_step: Optional[float] = 20.0) -> Track:
    line = () if centerline_step is None else centerline(centerline_step)
    return Track(id="prostokat", name="Prostokąt", start_finish=gate_at(SF_S),
                 sectors=tuple(gate_at(s) for s in sector_gates), centerline=line,
                 length_m=LAP_M if line else None)


class Drive:
    """The car's arc length over time: legs at constant speed one after
    another (a leg ending behind its start is driven in reverse)."""

    def __init__(self, start_s: float, t0: float = 1000.0):
        self.t0 = t0
        self._points = [(t0, start_s, 0.0)]          # (t, s, speed of the leg ending here)

    def to(self, s_end: float, speed: float) -> "Drive":
        t, s, _ = self._points[-1]
        self._points.append((t + abs(s_end - s) / speed, s_end, speed))
        return self

    @property
    def end_t(self) -> float:
        return self._points[-1][0]

    def t_at(self, s: float, nth: int = 0) -> float:
        """Time the car is at arc length s for the nth time (0 = first)."""
        seen = 0
        for (t0, s0, _), (t1, s1, _) in zip(self._points, self._points[1:]):
            if min(s0, s1) <= s <= max(s0, s1) and s0 != s1:
                if seen == nth:
                    return t0 + (t1 - t0) * (s - s0) / (s1 - s0)
                seen += 1
        raise ValueError(f"the drive never reaches s={s} ({nth})")

    def s_at(self, t: float) -> tuple[float, float]:
        """(arc length, speed m/s) at time t."""
        for (t0, s0, _), (t1, s1, v) in zip(self._points, self._points[1:]):
            if t <= t1:
                return s0 + (s1 - s0) * (t - t0) / (t1 - t0), v
        return self._points[-1][1], 0.0

    def samples(self, dt: float = 0.04, holes=(), hole: str = "nofix") -> list[GpsSample]:
        """A sample every dt seconds. Inside a hole (t_from, t_to) the receiver
        either reports no fix with a zero position ("nofix") or sends nothing
        at all ("missing")."""
        out = []
        k = 0
        while True:
            t = self.t0 + k * dt
            if t > self.end_t + 1e-9:
                return out
            k += 1
            s, v = self.s_at(t)
            if any(a <= t <= b for a, b in holes):
                if hole == "nofix":
                    out.append(GpsSample(t=t, lat=0.0, lon=0.0, fix=False))
                continue
            lat, lon = PROJ.to_latlon(xy_at(s))
            out.append(GpsSample(t=t, lat=lat, lon=lon, fix=True, speed_kmh=v * 3.6, sats=14))


class RecordingSink:
    """TimingSink that remembers every call, in order."""

    def __init__(self):
        self.events: list[tuple] = []

    def reset(self, track):
        self.events.append(("reset", track))

    def lap_started(self, lap_number, t):
        self.events.append(("lap_started", lap_number, t))

    def sector_completed(self, lap_number, sector, sector_time, t):
        self.events.append(("sector", lap_number, sector, sector_time, t))

    def lap_completed(self, result):
        self.events.append(("lap", result))

    def progress(self, lap_number, distance_m, fraction, delta_s):
        self.events.append(("progress", lap_number, distance_m, fraction, delta_s))

    def of(self, kind: str) -> list[tuple]:
        return [e for e in self.events if e[0] == kind]

    def laps(self):
        return [e[1] for e in self.of("lap")]

    def timing(self) -> list[tuple]:
        """Everything but progress (which comes ten times a second)."""
        return [e for e in self.events if e[0] != "progress"]
