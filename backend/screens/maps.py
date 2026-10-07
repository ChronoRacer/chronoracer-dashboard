"""
Map dicts for TrackMap.qml (spec §5.5 "Map"): a polyline, gates, an optional
marker and car position, in metres east/north of a local origin. Python does
the projection and thins long lines, so QML only scales and draws — and the
maps work with no internet (no tiles).
"""
from typing import Iterable, Optional, Sequence

from backend.tracks import geo
from backend.tracks.geo import XY, LatLon, LocalProjection
from backend.tracks.model import Gate, Track

MAX_POINTS = 500


def _xy(p: XY) -> list[float]:
    return [round(p[0], 1), round(p[1], 1)]


def thin(points: Sequence[XY], max_points: int = MAX_POINTS) -> list[XY]:
    """At most `max_points` vertices, keeping the shape (Douglas–Peucker with a
    growing tolerance). A very dense line (a file with 20 000 points) is first
    cut to every k-th point: for a drawing that loses nothing, and it keeps
    the simplification off the menu's time (~2.8 s on the Pi otherwise)."""
    if len(points) <= max_points:
        return list(points)
    if len(points) > 8 * max_points:
        k = -(-len(points) // (4 * max_points))
        points = list(points[::k]) + ([points[-1]] if (len(points) - 1) % k else [])
    return [points[i] for i in geo.simplify_to(points, max_points, 0.5)]


def gate_dict(a: XY, b: XY, label: str, role: str) -> dict:
    return {"a": _xy(a), "b": _xy(b), "label": label, "role": role}


def polyline_map(line: Sequence[XY], closed: bool = False, gates: Iterable[dict] = (),
                 marker: Optional[dict] = None, car: Optional[XY] = None) -> dict:
    return {"line": [_xy(p) for p in thin(line)], "closed": bool(closed and line),
            "gates": list(gates), "marker": marker, "car": _xy(car) if car is not None else None}


def gates_of(track: Track, proj: LocalProjection) -> list[dict]:
    def one(g: Gate, label: str, role: str) -> dict:
        return gate_dict(proj.to_xy(g.a), proj.to_xy(g.b), label, role)
    return [one(track.start_finish, "S/M", "start")] + [
        one(g, str(i), "sector") for i, g in enumerate(track.sectors, 1)]


def track_map(track: Track, car: Optional[LatLon] = None) -> dict:
    """The whole track: centre line (if any), start/finish and sector gates."""
    proj = LocalProjection(track.start_finish.midpoint())
    line = [proj.to_xy(p) for p in track.centerline]
    return polyline_map(line, closed=True, gates=gates_of(track, proj),
                        car=proj.to_xy(car) if car is not None else None)
