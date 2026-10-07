"""
Track model: a timing loop described by gates, plus an optional centre line
for the map, the position on track and the delta to the best lap.

Value objects only (frozen dataclasses). The file format, the repository, the
pendrive source and the lap recorder all produce and consume these same
objects — a track imported from a pendrive and one recorded by driving are
indistinguishable from here on
(docs/superpowers/specs/2026-10-07-menu-glowne-design.md §1.1).
"""
import re
import unicodedata
from dataclasses import dataclass

from backend.tracks.geo import LatLon, distance_m

MAX_SECTORS = 5                        # S1..S5 (driver ruling 2026-10-07)
MAX_SECTOR_GATES = MAX_SECTORS - 1     # 4 sector gates + the start/finish gate
MIN_GATE_M = 3.0
MAX_GATE_M = 200.0
MAX_NAME_LEN = 40
SOURCES = ("recorded", "imported", "migrated")
# The most centre-line points a track keeps in the car: plenty for the map and
# the delta (~3 m apart on a 4 km lap), cheap for the lap timer to search at
# 25 Hz. A recording or an imported file with more is simplified to it.
MAX_CENTERLINE_POINTS = 1500


class TrackError(ValueError):
    """A track (or a request about one) that can't be used — the message is
    meant for the driver, in Polish."""


@dataclass(frozen=True)
class Gate:
    """A timing line across the track. Driving forward, `a` is on the
    driver's left and `b` on the right; a crossing the other way (reversing
    out of the pits) is not a crossing."""
    a: LatLon
    b: LatLon

    def length_m(self) -> float:
        return distance_m(self.a, self.b)

    def midpoint(self) -> LatLon:
        return ((self.a[0] + self.b[0]) / 2.0, (self.a[1] + self.b[1]) / 2.0)


@dataclass(frozen=True)
class TrackInfo:
    """One row of a track list — everything but the (long) centre line."""
    id: str
    name: str
    sector_count: int
    length_m: float | None
    source: str
    created_at: float


@dataclass(frozen=True)
class Track:
    id: str
    name: str
    start_finish: Gate
    sectors: tuple[Gate, ...] = ()            # sector gates in driving order
    centerline: tuple[LatLon, ...] = ()       # closed loop from the start/finish; empty for migrated tracks
    length_m: float | None = None
    width_m: float | None = None
    source: str = "recorded"
    created_at: float = 0.0
    notes: str = ""

    def sector_count(self) -> int:
        return len(self.sectors) + 1

    def info(self) -> TrackInfo:
        return TrackInfo(self.id, self.name, self.sector_count(), self.length_m,
                         self.source, self.created_at)

    def validate(self) -> None:
        """Raise TrackError (Polish message) when the track can't be used."""
        if not self.id:
            raise TrackError("Tor nie ma identyfikatora")
        name = self.name.strip()
        if not name:
            raise TrackError("Nazwa toru nie może być pusta")
        if len(name) > MAX_NAME_LEN:
            raise TrackError(f"Nazwa toru może mieć najwyżej {MAX_NAME_LEN} znaków")
        if len(self.sectors) > MAX_SECTOR_GATES:
            raise TrackError(f"Najwyżej {MAX_SECTORS} sektorów ({MAX_SECTOR_GATES} bramki sektorów)")
        gates = [("start/meta", self.start_finish)]
        gates += [(f"sektora {i}", g) for i, g in enumerate(self.sectors, 1)]
        for label, gate in gates:
            _check_point(gate.a, f"bramki {label}")
            _check_point(gate.b, f"bramki {label}")
            length = gate.length_m()
            if not MIN_GATE_M <= length <= MAX_GATE_M:
                raise TrackError(f"Bramka {label} ma {length:.0f} m — dozwolone "
                                 f"{MIN_GATE_M:.0f}–{MAX_GATE_M:.0f} m")
        for p in self.centerline:
            _check_point(p, "linii środka")
        if self.source not in SOURCES:
            raise TrackError(f"Nieznane źródło toru: {self.source}")


def _check_point(p, where: str) -> None:
    try:
        lat, lon = float(p[0]), float(p[1])
    except (TypeError, ValueError, IndexError):
        raise TrackError(f"Złe współrzędne {where}") from None
    if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        raise TrackError(f"Współrzędne {where} poza zakresem")


_LSTROKE = str.maketrans({"ł": "l", "Ł": "L"})   # NFKD leaves ł alone


def _ascii(text: str) -> str:
    return unicodedata.normalize("NFKD", text.translate(_LSTROKE)).encode("ascii", "ignore").decode()


def slugify(name: str) -> str:
    """Stable id from a name: "Tor Poznań" -> "tor-poznan" (ASCII, dashes)."""
    slug = re.sub(r"[^a-z0-9]+", "-", _ascii(name).lower()).strip("-")
    return slug[:40].strip("-") or "tor"


# Polish alphabetical order: Lublin < Łódź < Modlin.
_PL_ORDER = "0123456789aąbcćdeęfghijklłmnńoópqrsśtuvwxyzźż"
_RANK = {c: i for i, c in enumerate(_PL_ORDER)}


def name_sort_key(name: str) -> tuple:
    """Sort key for names in Polish alphabetical order, case-insensitive;
    spaces before letters, anything unknown after them."""
    return tuple(-1 if c.isspace() else _RANK.get(c, 100 + ord(c))
                 for c in name.strip().casefold())


@dataclass(frozen=True)
class RecordedTrace:
    """The driven line: positions and their sample times (increasing)."""
    points: tuple[LatLon, ...]
    times: tuple[float, ...]

    def length_m(self) -> float:
        return sum(distance_m(p, q) for p, q in zip(self.points, self.points[1:]))
