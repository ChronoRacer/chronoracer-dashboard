"""
LapProgress — where the car is in the current lap and how it stands against
the best lap: distance from the start/finish, fraction of the lap, delta.

On a track with a centre line the position is the car's projection onto that
line, so the distance is "metres of track from the line", not metres driven
(a wide line or a lap out of the pits doesn't stretch the lap), and the delta
compares the two laps at the same place on the track. A track without one
(migrated from the old database) still gets a distance — the sum of the
steps between samples — but no fraction and no delta: without the line there
is no "same place" to compare at.

Positions come in as metres (x east, y north) in `projection`; the lap timer
passes its own projection so both work on the same coordinates.
"""
import bisect
import math
from typing import Optional

from backend.gps.motion import reachable_m
from backend.tracks import geo
from backend.tracks.geo import XY, LocalProjection
from backend.tracks.model import Track

SEARCH_WINDOW = 50         # vertices searched on each side of the last position
REFIND_M = 30.0            # farther than this from the line: search all of it …
REFIND_EVERY_S = 1.0       # … but at most once a second (sample time): off the line — in the
                           # pits, the paddock — a full search per 25 Hz sample is wasted work
BACKWARD_M = 100.0         # a position at most this far behind the last one is behind it
_MIN_LINE_M = 10.0         # a shorter "centre line" is treated as none
_CLOSED_M = 0.01           # last point this close to the first: the loop is closed


class LapProgress:
    """One timing session's progress: start_lap() at each start/finish
    crossing, update() with every position in the lap, end_lap() when it
    ends (the best lap's trace is the delta reference). Not thread-safe on
    its own — the lap timer calls it under its lock."""

    def __init__(self, track: Track, projection: Optional[LocalProjection] = None):
        self.projection = projection or LocalProjection(track.start_finish.midpoint())
        pts = [self.projection.to_xy(p) for p in track.centerline]
        if len(pts) >= 2 and math.dist(pts[0], pts[-1]) > _CLOSED_M:
            pts.append(pts[0])
        cum = geo.cumulative_lengths(pts) if pts else [0.0]
        if len(pts) >= 3 and cum[-1] >= _MIN_LINE_M:
            self._pts, self._cum = pts, cum
            self.length_m: Optional[float] = cum[-1]
            # Distances count from the start/finish gate, wherever the line begins.
            self._s0 = geo.project(pts, cum, self.projection.to_xy(track.start_finish.midpoint()))[0]
        else:
            self._pts, self._cum = [], []
            self.length_m = None
            self._s0 = 0.0
        self._idx: Optional[int] = None          # segment of the last position (local search)
        self._last_refind: Optional[float] = None  # sample time of the last full search
        self._off_line = False                   # the last position was farther than REFIND_M
        self._lap_t0: Optional[float] = None
        self._along = 0.0                        # distance in this lap, unwrapped around the line
        self._along_t: Optional[float] = None    # sample time of the last accepted position
        self._steps = 0.0                        # distance from summed steps (no centre line)
        self._last_xy: Optional[XY] = None
        self._trace_s: list[float] = [0.0]       # this lap: distance …
        self._trace_t: list[float] = [0.0]       # … and the lap time there
        self._best_s: list[float] = []           # the best lap's trace
        self._best_t: list[float] = []

    @property
    def lap_distance_m(self) -> float:
        """Track covered in the running lap, not capped at one lap (with a
        centre line: unwrapped along it; without one: summed steps) — more
        than a lap's length means the start/finish crossing was missed."""
        return self._along if self.length_m is not None else self._steps

    def start_lap(self, t: float, at: Optional[XY] = None) -> None:
        """A lap starts at sample time t; `at` = where the line was crossed."""
        self._lap_t0 = t
        self._along = 0.0
        self._along_t = t
        self._steps = 0.0
        self._last_xy = at
        self._trace_s, self._trace_t = [0.0], [0.0]

    def end_lap(self, lap_time: float, best: bool) -> None:
        """The lap just ended; its trace becomes the reference when it was
        the best lap so far."""
        if best and self.length_m is not None:
            if self._trace_s[-1] < self.length_m:
                self._trace_s.append(self.length_m)
                self._trace_t.append(lap_time)
            self._best_s, self._best_t = self._trace_s, self._trace_t
        self._trace_s, self._trace_t = [0.0], [0.0]
        self._lap_t0 = None

    def update(self, t: float, xy: XY) -> tuple[float, float, Optional[float]]:
        """(distance_m, fraction, delta_s) of the running lap at sample time t."""
        elapsed = 0.0 if self._lap_t0 is None else t - self._lap_t0
        if self.length_m is None:
            if self._last_xy is not None:
                self._steps += math.dist(self._last_xy, xy)
            self._last_xy = xy
            return self._steps, 0.0, None
        length = self.length_m
        search_state = (self._idx, self._off_line, self._last_refind)
        raw = (self._locate(xy, t) - self._s0) % length
        # Unwrap around the loop, forward first: a car only ever goes a little
        # way back (GPS noise, a spin), so just after the start a point a metre
        # short of the line is at -1 m, not at the end of the lap, while a jump
        # far ahead after a dropout stays ahead.
        floor = self._along - min(BACKWARD_M, length / 2.0)
        along = floor + (raw - floor) % length
        if self._along_t is not None and abs(along - self._along) > reachable_m(t - self._along_t):
            # More track than a car covers in the time: the position snapped to
            # another stretch of the line (the far side of a hairpin) or the fix
            # was bad. The lap stays where it was, and so does the search, so
            # one such point can't add a whole lap to the distance.
            self._idx, self._off_line, self._last_refind = search_state
        else:
            self._along, self._along_t = along, t
        distance = min(max(self._along, 0.0), length)
        if distance > self._trace_s[-1]:
            self._trace_s.append(distance)
            self._trace_t.append(elapsed)
        return distance, distance / length, self._delta(distance, elapsed)

    def _locate(self, xy: XY, t: float) -> float:
        """Arc length of the closest point of the centre line: near the last
        position first (so a parallel straight close by can't capture the
        car), the whole line when that is too far off."""
        pts, cum = self._pts, self._cum
        segments = len(pts) - 1                  # the last vertex is the first: closed loop
        best = None
        if self._idx is not None and 2 * SEARCH_WINDOW + 1 < segments:
            lo, hi = self._idx - SEARCH_WINDOW, self._idx + SEARCH_WINDOW + 1
            if lo < 0:                           # the window wraps past the start …
                windows = [(0, hi), (segments + lo, segments)]
            elif hi > segments:                  # … or past the end of the loop
                windows = [(lo, segments), (0, hi - segments)]
            else:
                windows = [(lo, hi)]
            best = min((geo.project(pts, cum, xy, a, b) for a, b in windows), key=lambda r: r[1])
        if best is None or best[1] > REFIND_M:
            # A jump (after a dropout) is searched at once; staying off the
            # line (pits, paddock) only once a second.
            due = (not self._off_line or self._last_refind is None
                   or t - self._last_refind >= REFIND_EVERY_S)
            if best is None or due:
                best = geo.project(pts, cum, xy)
                self._last_refind = t
        self._off_line = best[1] > REFIND_M
        s = best[0]
        self._idx = min(max(bisect.bisect_right(cum, s) - 1, 0), segments - 1)
        return s

    def _delta(self, distance: float, elapsed: float) -> Optional[float]:
        s, t = self._best_s, self._best_t
        if len(s) < 2:
            return None
        i = bisect.bisect_right(s, distance) - 1     # s[0] == 0 <= distance
        if i >= len(s) - 1:
            return elapsed - t[-1]
        f = (distance - s[i]) / (s[i + 1] - s[i])
        return elapsed - (t[i] + f * (t[i + 1] - t[i]))
