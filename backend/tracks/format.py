"""
Track files: the "electra-track" JSON format, version 1.

One format for every way a track travels — a pendrive today, the pit wall or
the server later — and the same bytes are what the in-car repository stores,
so there is exactly one (de)serialisation of a Track to get right
(docs/superpowers/specs/2026-10-07-menu-glowne-design.md §1.3).

A file is foreign input: anything wrong with it becomes a TrackFormatError
whose message the driver can read (Polish), never a crash. Other formats
(GPX, GeoJSON…) would be further TrackFormat implementations next to this one.
"""
import json
import math
from typing import Optional, Protocol, Sequence

from backend.tracks.geo import LatLon, LocalProjection, polyline_length
from backend.tracks.model import (MAX_SECTOR_GATES, MAX_SECTORS, SOURCES, Gate, Track, TrackError,
                                  TrackInfo, slugify)

FORMAT_ID = "electra-track"
FORMAT_VERSION = 1
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_CENTERLINE_POINTS = 20_000
COORD_DECIMALS = 7                     # ~1 cm — far below GPS noise
DEFAULT_SOURCE = "imported"            # a file that doesn't say where it came from


class TrackFormatError(TrackError):
    """A track file that can't be used. A TrackError, so callers that take a
    track from anywhere (file, model checks) catch one exception type; the
    message is meant for the driver, in Polish."""


class TrackFormat(Protocol):
    name: str                          # e.g. "electra-track v1"
    extensions: tuple[str, ...]        # lower case, with the dot: (".json",)

    def can_decode(self, data: bytes) -> bool:
        """Whether `data` claims to be this format (decode may still refuse
        it, with the reason); never raises."""

    def decode(self, data: bytes) -> Track:
        """The track in `data`; TrackFormatError (Polish) when it can't be used."""

    def encode(self, track: Track) -> bytes: ...


def loop_length_m(centerline: Sequence[LatLon]) -> Optional[float]:
    """Length of a centre line as the closed loop it describes (the closing
    step back to the first point counts; it is ~0 when the line already ends
    where it starts), rounded to 0.1 m. None for fewer than two points."""
    if len(centerline) < 2:
        return None
    proj = LocalProjection(centerline[0])
    return round(polyline_length([proj.to_xy(p) for p in centerline], closed=True), 1)


class ElectraTrackJson:
    """electra-track v1: UTF-8 JSON (a BOM is tolerated), coordinates as
    [lat, lon] with 7 decimals. `lengthM` always follows the centre line when
    there is one, so it can't disagree with it; unknown keys are ignored, so
    a newer writer can add optional fields without breaking this reader."""

    name = f"{FORMAT_ID} v{FORMAT_VERSION}"
    extensions = (".json",)

    def can_decode(self, data: bytes) -> bool:
        try:
            doc = _load(data)
        except TrackFormatError:
            return False
        return isinstance(doc, dict) and doc.get("format") == FORMAT_ID

    def decode(self, data: bytes) -> Track:
        doc = _document(data)
        name = _name(doc)
        if doc.get("startFinish") is None:
            raise TrackFormatError("Brak linii start/meta (pole „startFinish”)")
        start_finish = _gate(doc["startFinish"], "startFinish")

        raw_sectors = _list(doc, "sectors")
        if len(raw_sectors) > MAX_SECTOR_GATES:
            raise TrackFormatError(f"Najwyżej {MAX_SECTORS} sektorów ({MAX_SECTOR_GATES} bramki sektorów)")
        sectors = tuple(_gate(g, f"sectors[{i}]") for i, g in enumerate(raw_sectors))

        raw_line = _list(doc, "centerline")
        _check_centerline_size(len(raw_line))
        centerline = tuple(_point(p, "centerline") for p in raw_line)

        length = (loop_length_m(centerline) if centerline
                  else _number("lengthM", doc.get("lengthM")))
        track = Track(
            id=_id(doc, name),
            name=name,
            start_finish=start_finish,
            sectors=sectors,
            centerline=centerline,
            length_m=length,
            width_m=_number("widthM", doc.get("widthM"), positive=True),
            source=_source(doc),
            created_at=_number("createdAt", doc.get("createdAt")) or 0.0,
            notes=_text(doc, "notes", ""),
        )
        try:
            track.validate()
        except TrackError as e:
            raise TrackFormatError(str(e)) from None
        return track

    def decode_info(self, data: bytes) -> TrackInfo:
        """The list row of a file without reading its centre line or gates —
        for files this format wrote (the repository's own rows), whose
        lengthM already follows the line. A track list stays quick however
        long the centre lines are; decode() is still the full check."""
        doc = _document(data)
        name = _name(doc)
        return TrackInfo(
            id=_id(doc, name),
            name=name,
            sector_count=len(_list(doc, "sectors")) + 1,
            length_m=_number("lengthM", doc.get("lengthM")),
            source=_source(doc),
            created_at=_number("createdAt", doc.get("createdAt")) or 0.0,
        )

    def encode(self, track: Track) -> bytes:
        """The file for `track`; TrackError when the track itself is invalid
        (a writer must never produce a file its reader refuses)."""
        track.validate()
        _check_centerline_size(len(track.centerline))
        centerline = [_point_out(p) for p in track.centerline]
        doc: dict = {
            "format": FORMAT_ID,
            "version": FORMAT_VERSION,
            "id": track.id,
            "name": track.name,
            "startFinish": _gate_out(track.start_finish),
            "sectors": [_gate_out(g) for g in track.sectors],
            "centerline": centerline,
        }
        # From the written (rounded) points, so the reader computes the same.
        length = loop_length_m(centerline) if centerline else _number("lengthM", track.length_m)
        if length is not None:
            doc["lengthM"] = round(length, 1)
        width = _number("widthM", track.width_m, positive=True)
        if width is not None:
            doc["widthM"] = width
        doc["source"] = track.source
        doc["createdAt"] = _number("createdAt", track.created_at) or 0.0
        doc["notes"] = track.notes
        text = json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        return text.encode("utf-8")


FORMATS: tuple[TrackFormat, ...] = (ElectraTrackJson(),)


def _source(doc: dict) -> str:
    """Where the track came from, as this car names it: a file from another
    system ("server", "pit wall"…) is simply an imported track."""
    source = _text(doc, "source", DEFAULT_SOURCE)
    return source if source in SOURCES else DEFAULT_SOURCE


# ── reading helpers ─────────────────────────────────────────────────────────

def _reject_constant(name: str):
    raise ValueError(f"{name} is not a number")


def _load(data: bytes):
    """Bytes → parsed JSON, with the size and encoding limits applied."""
    if len(data) > MAX_FILE_BYTES:
        raise TrackFormatError(f"Plik toru jest za duży (najwyżej {MAX_FILE_BYTES // (1024 * 1024)} MB)")
    try:
        text = bytes(data).decode("utf-8-sig")
    except UnicodeDecodeError:
        raise TrackFormatError("Plik toru musi być zapisany w UTF-8") from None
    try:
        return json.loads(text, parse_constant=_reject_constant)
    except (ValueError, RecursionError):        # JSONDecodeError is a ValueError
        raise TrackFormatError("Plik toru nie jest poprawnym plikiem JSON") from None


def _document(data: bytes) -> dict:
    """The parsed file, once it is known to be electra-track of a version
    this reader understands."""
    doc = _load(data)
    if not isinstance(doc, dict) or doc.get("format") != FORMAT_ID:
        raise TrackFormatError(f"Ten plik nie jest plikiem toru {FORMAT_ID}")
    _check_version(doc.get("version"))
    return doc


def _name(doc: dict) -> str:
    name = doc.get("name")
    if name is None:
        raise TrackFormatError("Pole „name” (nazwa toru) jest wymagane")
    if not isinstance(name, str):
        raise TrackFormatError("Pole „name” (nazwa toru) musi być tekstem")
    return name.strip()


def _id(doc: dict, name: str) -> str:
    return _text(doc, "id", "").strip() or slugify(name)


def _check_version(version) -> None:
    if version is None:
        raise TrackFormatError("Brak wersji formatu pliku toru (pole „version”)")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise TrackFormatError("Zła wersja formatu pliku toru (pole „version”)")
    if version > FORMAT_VERSION:
        raise TrackFormatError(f"To nowsza wersja formatu toru ({version}) — "
                               f"ta aplikacja czyta wersję {FORMAT_VERSION}; zaktualizuj ją")


_NUMBER_TYPES = (int, float)           # exact types: json gives bool for true/false, which must not count


def _is_number(v) -> bool:
    return type(v) in _NUMBER_TYPES


def _finite(v) -> Optional[float]:
    try:
        f = float(v)
    except OverflowError:                  # an integer too big for a float
        return None
    return f if math.isfinite(f) else None


def _point(p, where: str) -> LatLon:
    # Called for every centre-line point (up to 20 000), hence the plain checks.
    if type(p) is list and len(p) == 2:
        lat, lon = p
        if type(lat) in _NUMBER_TYPES and type(lon) in _NUMBER_TYPES:
            lat, lon = _finite(lat), _finite(lon)
            if lat is not None and lon is not None:
                return (lat, lon)
    raise TrackFormatError(f"Złe współrzędne w „{where}” — oczekiwane [szerokość, długość]")


def _gate(g, where: str) -> Gate:
    if not isinstance(g, dict) or "a" not in g or "b" not in g:
        raise TrackFormatError(f"Zła bramka „{where}” — oczekiwane {{\"a\": [..], \"b\": [..]}}")
    return Gate(_point(g["a"], where), _point(g["b"], where))


def _list(doc: dict, key: str) -> list:
    value = doc.get(key)
    if value is None:
        return []
    if not isinstance(value, list):
        raise TrackFormatError(f"Pole „{key}” musi być listą")
    return value


def _text(doc: dict, key: str, default: str) -> str:
    value = doc.get(key)
    if value is None:
        return default
    if not isinstance(value, str):
        raise TrackFormatError(f"Pole „{key}” musi być tekstem")
    return value


def _number(key: str, value, positive: bool = False) -> Optional[float]:
    """An optional number field: None stays None, anything else must be a
    finite number ≥ 0 (> 0 when `positive`)."""
    if value is None:
        return None
    f = _finite(value) if _is_number(value) else None
    if f is None or f < 0.0 or (positive and f == 0.0):
        raise TrackFormatError(f"Pole „{key}” musi być liczbą {'dodatnią' if positive else 'nieujemną'}")
    return f


def _check_centerline_size(n: int) -> None:
    if n > MAX_CENTERLINE_POINTS:
        limit = f"{MAX_CENTERLINE_POINTS:,}".replace(",", " ")
        raise TrackFormatError(f"Linia środka może mieć najwyżej {limit} punktów")
    if n == 1:
        raise TrackFormatError("Linia środka musi mieć co najmniej 2 punkty")


# ── writing helpers ─────────────────────────────────────────────────────────

def _point_out(p: LatLon) -> list[float]:
    return [round(float(p[0]), COORD_DECIMALS), round(float(p[1]), COORD_DECIMALS)]


def _gate_out(g: Gate) -> dict:
    return {"a": _point_out(g.a), "b": _point_out(g.b)}
