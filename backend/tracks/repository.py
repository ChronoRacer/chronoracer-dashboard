"""
Track repository: the one place tracks are kept in the car.

Screens, the race mode and the importers depend on the TrackRepository
contract; SqliteTrackRepository keeps the tracks in the SQLite file the old
track profiles lived in (config.TRACK_PROFILES_DB, passed in by the caller).
Each track is stored as its electra-track file (backend/tracks/format.py), so
storing and exchanging a track is one (de)serialisation, not two.

The old `track_profiles` table (centre + heading + width per line, at most two
sectors) is carried over once, the first time the file is opened; the table
itself is left as it was. Edits are rare, so every call opens and closes its
own connection — nothing is cached and nothing stays locked.
(docs/superpowers/specs/2026-10-07-menu-glowne-design.md §1.4)
"""
from __future__ import annotations

import json
import math
import os
import sqlite3
import time
from contextlib import contextmanager
from dataclasses import replace
from typing import Callable, Iterator, Optional, Protocol, TypeVar

from backend.tracks.format import ElectraTrackJson
from backend.tracks.geo import LocalProjection, gate_across, simplify_latlon
from backend.tracks.model import (MAX_CENTERLINE_POINTS, MAX_GATE_M, MAX_NAME_LEN, MIN_GATE_M, Gate,
                                  Track, TrackError, TrackInfo, name_sort_key, slugify)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks (
    id         TEXT PRIMARY KEY,
    name       TEXT NOT NULL,
    name_key   TEXT NOT NULL UNIQUE,
    data       TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
"""

_UPSERT = """
INSERT INTO tracks (id, name, name_key, data, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)
ON CONFLICT(id) DO UPDATE SET name = excluded.name, name_key = excluded.name_key,
    data = excluded.data, created_at = excluded.created_at, updated_at = excluded.updated_at
"""

_LEGACY_TABLE = "track_profiles"
_LEGACY_MARKER = "legacy_migrated"
_LEGACY_DEFAULT_WIDTH_M = 50.0         # what the old editor gave a new line
_FALLBACK_NAME = "Tor"

_FORMAT = ElectraTrackJson()
_Row = TypeVar("_Row", Track, TrackInfo)


class TrackRepository(Protocol):
    def list(self) -> list[TrackInfo]:
        """Every track, in Polish alphabetical order of the name."""

    def get(self, track_id: str) -> Optional[Track]: ...

    def save(self, track: Track) -> Track:
        """Insert, or replace the track with the same id. A name already used
        by another track gets " 2", " 3"… — a save never overwrites a
        different track. Returns the track as stored."""

    def rename(self, track_id: str, name: str) -> Track:
        """TrackError (Polish) when there is no such track, the name is bad
        or another track has it."""

    def delete(self, track_id: str) -> bool: ...

    def unique_name(self, base: str, exclude_id: Optional[str] = None) -> str:
        """`base`, or "base 2", "base 3"… — the first one no other track has."""

    def unique_id(self, base: str) -> str:
        """slugify(base), or "slug-2", "slug-3"… — the first id not in use."""


def name_key(name: str) -> str:
    """What two names are compared by: "Tor Poznań" and " tor poznań" clash."""
    return name.strip().casefold()


class SqliteTrackRepository:
    """TrackRepository in one SQLite file: table `tracks` (the file of each
    track in `data`) and `meta` (the migration marker)."""

    def __init__(self, path: str, clock: Callable[[], float] = time.time):
        self._path = path
        self._clock = clock
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
        try:
            with self._connect() as conn:
                self._migrate_legacy(conn)
        except sqlite3.Error as e:            # a damaged old table must not stop the app
            print(f"[tracks] old track list not migrated: {e}")

    # ── TrackRepository ──────────────────────────────────────────────────

    def list(self) -> list[TrackInfo]:
        with self._connect() as conn:
            rows = conn.execute("SELECT id, data FROM tracks").fetchall()
        infos = [info for info in (self._read(_FORMAT.decode_info, i, d) for i, d in rows)
                 if info is not None]
        infos.sort(key=lambda info: (name_sort_key(info.name), info.id))
        return infos

    def get(self, track_id: str) -> Optional[Track]:
        with self._connect() as conn:
            row = conn.execute("SELECT id, data FROM tracks WHERE id = ?", (track_id,)).fetchone()
        return self._read(_FORMAT.decode, *row) if row else None

    def save(self, track: Track) -> Track:
        track.validate()          # before numbering: a bad name must be refused, not "fixed"
        with self._connect() as conn:
            name = self._unique_name(conn, track.name, exclude_id=track.id)
            return self._store(conn, replace(track, name=name))

    def rename(self, track_id: str, name: str) -> Track:
        with self._connect() as conn:
            row = conn.execute("SELECT data FROM tracks WHERE id = ?", (track_id,)).fetchone()
            if row is None:
                raise TrackError("Nie ma takiego toru")
            track = replace(_FORMAT.decode(row[0].encode("utf-8")), id=track_id, name=name.strip())
            track.validate()
            if name_key(track.name) in self._taken_names(conn, exclude_id=track_id):
                raise TrackError(f"Tor o nazwie „{track.name}” już istnieje")
            return self._store(conn, track)

    def delete(self, track_id: str) -> bool:
        with self._connect() as conn:
            return conn.execute("DELETE FROM tracks WHERE id = ?", (track_id,)).rowcount > 0

    def unique_name(self, base: str, exclude_id: Optional[str] = None) -> str:
        with self._connect() as conn:
            return self._unique_name(conn, base, exclude_id)

    def unique_id(self, base: str) -> str:
        with self._connect() as conn:
            return self._unique_id(conn, base)

    # ── internals ────────────────────────────────────────────────────────

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """A connection for one call: committed on success, always closed
        (closing without a commit drops a failed call's changes; sqlite3's own
        `with conn:` commits but never closes)."""
        conn = sqlite3.connect(self._path, timeout=5.0)
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _store(self, conn: sqlite3.Connection, track: Track) -> Track:
        """Write `track` (insert or replace by id) and return it as get() will
        give it back: coordinates rounded, length taken from the centre line,
        a missing creation time set to now."""
        now = self._clock()
        if len(track.centerline) > MAX_CENTERLINE_POINTS:   # e.g. an imported 20 000-point line
            track = replace(track, centerline=tuple(simplify_latlon(track.centerline, MAX_CENTERLINE_POINTS)))
        data = _FORMAT.encode(replace(track, created_at=track.created_at or now))
        stored = _FORMAT.decode(data)
        conn.execute(_UPSERT, (stored.id, stored.name, name_key(stored.name), data.decode("utf-8"),
                               stored.created_at, now))
        return stored

    @staticmethod
    def _read(reader: Callable[[bytes], _Row], track_id: str, data: str) -> Optional[_Row]:
        """A stored row through `reader` (the full decode, or the quick list
        row); None, logged, when it can't be read — one damaged row must not
        take the whole list down. The row's id wins over the one in data."""
        try:
            item = reader(data.encode("utf-8"))
        except TrackError as e:
            print(f"[tracks] stored track {track_id!r} can't be read, skipped: {e}")
            return None
        return item if item.id == track_id else replace(item, id=track_id)

    def _taken_names(self, conn: sqlite3.Connection, exclude_id: Optional[str]) -> set[str]:
        rows = conn.execute("SELECT name_key FROM tracks WHERE ? IS NULL OR id != ?",
                            (exclude_id, exclude_id)).fetchall()
        return {key for (key,) in rows}

    def _unique_name(self, conn: sqlite3.Connection, base: str, exclude_id: Optional[str] = None) -> str:
        base = base.strip()[:MAX_NAME_LEN].rstrip() or _FALLBACK_NAME
        taken = self._taken_names(conn, exclude_id)
        if name_key(base) not in taken:
            return base
        n = 2
        while True:
            suffix = f" {n}"
            candidate = base[:MAX_NAME_LEN - len(suffix)].rstrip() + suffix
            if name_key(candidate) not in taken:
                return candidate
            n += 1

    def _unique_id(self, conn: sqlite3.Connection, base: str) -> str:
        slug = slugify(base)
        taken = {track_id for (track_id,) in conn.execute("SELECT id FROM tracks")}
        if slug not in taken:
            return slug
        n = 2
        while f"{slug}-{n}" in taken:
            n += 1
        return f"{slug}-{n}"

    # ── the old track_profiles table ─────────────────────────────────────

    def _migrate_legacy(self, conn: sqlite3.Connection) -> None:
        """Carry the old track profiles over, once. One transaction: either
        every usable row and the marker are written, or nothing is."""
        if conn.execute("SELECT 1 FROM meta WHERE key = ?", (_LEGACY_MARKER,)).fetchone():
            return
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
                            (_LEGACY_TABLE,)).fetchone():
            return
        conn.row_factory = sqlite3.Row
        rows = conn.execute(f"SELECT * FROM {_LEGACY_TABLE} ORDER BY id").fetchall()
        conn.row_factory = None
        migrated = unconfigured = failed = 0
        for row in rows:
            try:
                track = _legacy_track(row)
                if track is None:
                    unconfigured += 1
                    continue
                name = self._unique_name(conn, track.name)
                self._store(conn, replace(track, name=name, id=self._unique_id(conn, name)))
                migrated += 1
            except (TrackError, KeyError, IndexError, TypeError, ValueError) as e:
                failed += 1
                print(f"[tracks] old track {_row_name(row)!r} not migrated: {e}")
        conn.execute("INSERT INTO meta (key, value) VALUES (?, ?)", (_LEGACY_MARKER, json.dumps(
            {"at": self._clock(), "tracks": migrated, "noStartLine": unconfigured, "failed": failed})))
        print(f"[tracks] migrated {migrated} old track(s); skipped {unconfigured} without a start "
              f"line, {failed} unusable")


def _row_name(row: sqlite3.Row) -> str:
    try:
        return str(row["name"])
    except (KeyError, IndexError):
        return "?"


def _legacy_track(row: sqlite3.Row) -> Optional[Track]:
    """An old profile as a Track (no centre line), or None when its start
    line was never set (0/0)."""
    start = _legacy_gate(row, "start")
    if start is None:
        return None
    sectors = tuple(g for g in (_legacy_gate(row, "sector1"), _legacy_gate(row, "sector2"))
                    if g is not None)
    name = str(row["name"] or "").strip()[:MAX_NAME_LEN].rstrip() or _FALLBACK_NAME
    return Track(id=slugify(name), name=name, start_finish=start, sectors=sectors,
                 source="migrated", created_at=float(row["created_ts"] or 0.0),
                 notes=str(row["notes"] or ""))


def _legacy_gate(row: sqlite3.Row, prefix: str) -> Optional[Gate]:
    """An old line (centre, compass heading of travel, width) as a gate:
    square to the heading, `a` on the driver's left. None when not set."""
    lat, lon = float(row[f"{prefix}_lat"]), float(row[f"{prefix}_lon"])
    if lat == 0.0 and lon == 0.0:
        return None
    heading = math.radians(float(row[f"{prefix}_heading"]))
    travel = (math.sin(heading), math.cos(heading))            # compass: 0 = north, 90 = east
    a, b = gate_across((0.0, 0.0), travel, _legacy_width(row[f"{prefix}_width"]))
    proj = LocalProjection((lat, lon))
    return Gate(proj.to_latlon(a), proj.to_latlon(b))


def _legacy_width(width) -> float:
    """Old widths were free numbers; a gate must be 3–200 m."""
    try:
        w = float(width)
    except (TypeError, ValueError):
        return _LEGACY_DEFAULT_WIDTH_M
    if not math.isfinite(w) or w <= 0.0:
        return _LEGACY_DEFAULT_WIDTH_M
    # Half a metre inside the limits: projecting and rounding the ends moves
    # a gate's measured length by a few centimetres either way.
    return min(max(w, MIN_GATE_M + 0.5), MAX_GATE_M - 0.5)
