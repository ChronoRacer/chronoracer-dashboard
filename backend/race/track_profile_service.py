"""
TrackProfileService — SQLite-backed storage for GPS track profiles.

A track profile stores:
  • track name + notes
  • map centre and zoom (for restoring the map view)
  • start/finish line  (lat, lon, heading°, width m)
  • sector-1 line      (lat, lon, heading°, width m)
  • sector-2 line      (lat, lon, heading°, width m)

All operations are synchronous (no background thread — edits are rare).
Database: tracks/track_profiles.db  (directory created automatically).

Bus events published
────────────────────
  event/track_profile_loaded   dict   full profile dict
"""

import json
import os
import sqlite3
import time
from contextlib import contextmanager
from typing import Optional

from backend.data_bus.telemetry_bus import TelemetryBus

_SCHEMA = """
CREATE TABLE IF NOT EXISTS track_profiles (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT    NOT NULL UNIQUE,
    notes           TEXT    NOT NULL DEFAULT '',
    created_ts      REAL    NOT NULL,
    map_lat         REAL    NOT NULL DEFAULT 0.0,
    map_lon         REAL    NOT NULL DEFAULT 0.0,
    map_zoom        INTEGER NOT NULL DEFAULT 15,
    start_lat       REAL    NOT NULL DEFAULT 0.0,
    start_lon       REAL    NOT NULL DEFAULT 0.0,
    start_heading   REAL    NOT NULL DEFAULT 90.0,
    start_width     REAL    NOT NULL DEFAULT 50.0,
    sector1_lat     REAL    NOT NULL DEFAULT 0.0,
    sector1_lon     REAL    NOT NULL DEFAULT 0.0,
    sector1_heading REAL    NOT NULL DEFAULT 90.0,
    sector1_width   REAL    NOT NULL DEFAULT 50.0,
    sector2_lat     REAL    NOT NULL DEFAULT 0.0,
    sector2_lon     REAL    NOT NULL DEFAULT 0.0,
    sector2_heading REAL    NOT NULL DEFAULT 90.0,
    sector2_width   REAL    NOT NULL DEFAULT 50.0
);
"""

_COLUMNS = [
    "id", "name", "notes", "created_ts",
    "map_lat", "map_lon", "map_zoom",
    "start_lat", "start_lon", "start_heading", "start_width",
    "sector1_lat", "sector1_lon", "sector1_heading", "sector1_width",
    "sector2_lat", "sector2_lon", "sector2_heading", "sector2_width",
]


class TrackProfileService:
    def __init__(self, bus: TelemetryBus, db_path: str):
        self._bus     = bus
        self._db_path = db_path
        self._active: Optional[dict] = None
        os.makedirs(os.path.dirname(db_path) if os.path.dirname(db_path) else ".", exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    # ── CRUD ─────────────────────────────────────────────────────────────────

    def get_all(self) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM track_profiles ORDER BY name"
            ).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def get(self, profile_id: int) -> Optional[dict]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM track_profiles WHERE id = ?", (profile_id,)
            ).fetchone()
        return self._row_to_dict(row) if row else None

    def save(self, d: dict) -> int:
        """Insert a new profile or update an existing one (by id). Returns the row id.

        Names are kept unique by appending " 2", " 3", … on collision, so a save
        never silently overwrites a different track (the old INSERT OR REPLACE on
        the UNIQUE name could clobber an unrelated profile).
        """
        now = time.time()
        pid = d.get("id")
        with self._connect() as conn:
            name = self._unique_name(conn, d.get("name") or "New Track", exclude_id=pid)
            if pid:
                conn.execute(
                    """UPDATE track_profiles SET
                        name=?, notes=?,
                        map_lat=?, map_lon=?, map_zoom=?,
                        start_lat=?, start_lon=?, start_heading=?, start_width=?,
                        sector1_lat=?, sector1_lon=?, sector1_heading=?, sector1_width=?,
                        sector2_lat=?, sector2_lon=?, sector2_heading=?, sector2_width=?
                    WHERE id=?""",
                    (
                        name, d.get("notes", ""),
                        d.get("map_lat", 0.0), d.get("map_lon", 0.0), d.get("map_zoom", 15),
                        d.get("start_lat", 0.0), d.get("start_lon", 0.0),
                        d.get("start_heading", 90.0), d.get("start_width", 50.0),
                        d.get("sector1_lat", 0.0), d.get("sector1_lon", 0.0),
                        d.get("sector1_heading", 90.0), d.get("sector1_width", 50.0),
                        d.get("sector2_lat", 0.0), d.get("sector2_lon", 0.0),
                        d.get("sector2_heading", 90.0), d.get("sector2_width", 50.0),
                        pid,
                    ),
                )
                saved_id = pid
            else:
                cur = conn.execute(
                    """INSERT INTO track_profiles
                        (name, notes, created_ts,
                         map_lat, map_lon, map_zoom,
                         start_lat, start_lon, start_heading, start_width,
                         sector1_lat, sector1_lon, sector1_heading, sector1_width,
                         sector2_lat, sector2_lon, sector2_heading, sector2_width)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (
                        name, d.get("notes", ""), now,
                        d.get("map_lat", 0.0), d.get("map_lon", 0.0), d.get("map_zoom", 15),
                        d.get("start_lat", 0.0), d.get("start_lon", 0.0),
                        d.get("start_heading", 90.0), d.get("start_width", 50.0),
                        d.get("sector1_lat", 0.0), d.get("sector1_lon", 0.0),
                        d.get("sector1_heading", 90.0), d.get("sector1_width", 50.0),
                        d.get("sector2_lat", 0.0), d.get("sector2_lon", 0.0),
                        d.get("sector2_heading", 90.0), d.get("sector2_width", 50.0),
                    ),
                )
                saved_id = cur.lastrowid
        # If the edited profile is the one currently armed for lap timing, refresh
        # the cached copy and re-publish so crossing lines update live.
        if self._active and self._active.get("id") == saved_id:
            self._active = self.get(saved_id)
            if self._active:
                self._bus.publish("event/track_profile_loaded", self._active)
        return saved_id

    def rename(self, profile_id: int, name: str) -> bool:
        with self._connect() as conn:
            new_name = self._unique_name(conn, name or "New Track", exclude_id=profile_id)
            cur = conn.execute(
                "UPDATE track_profiles SET name=? WHERE id=?", (new_name, profile_id)
            )
            changed = cur.rowcount
        if changed == 0:
            return False
        if self._active and self._active.get("id") == profile_id:
            self._active = self.get(profile_id)
            if self._active:
                self._bus.publish("event/track_profile_loaded", self._active)
        return True

    def delete(self, profile_id: int) -> bool:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM track_profiles WHERE id = ?", (profile_id,)
            )
            deleted = cur.rowcount
        if self._active and self._active.get("id") == profile_id:
            self._active = None
        return deleted > 0

    # ── Active profile ────────────────────────────────────────────────────────

    def load_active(self, profile_id: int) -> bool:
        profile = self.get(profile_id)
        if profile is None:
            return False
        self._active = profile
        self._bus.publish("event/track_profile_loaded", profile)
        print(f"[TrackProfileService] loaded: {profile['name']}")
        return True

    @property
    def active_profile(self) -> Optional[dict]:
        return self._active

    # ── Export / Import ───────────────────────────────────────────────────────

    def export_json(self, profile_id: int) -> str:
        profile = self.get(profile_id)
        if profile is None:
            return "{}"
        export = dict(profile)
        export.pop("id", None)  # strip DB id so import treats it as new
        return json.dumps(export, indent=2)

    def import_json(self, json_str: str) -> int:
        try:
            d = json.loads(json_str)
        except json.JSONDecodeError as e:
            print(f"[TrackProfileService] import_json error: {e}")
            return -1
        d.pop("id", None)
        return self.save(d)

    # ── Internal ──────────────────────────────────────────────────────────────

    @contextmanager
    def _connect(self):
        """Open a connection, commit on success, and ALWAYS close it. sqlite3's
        own `with conn:` commits/rolls back but never closes, so every CRUD call
        used to leak a connection/file descriptor."""
        conn = sqlite3.connect(self._db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def _row_to_dict(self, row) -> dict:
        return {col: row[col] for col in _COLUMNS if col in row.keys()}

    def _unique_name(self, conn, base: str, exclude_id: Optional[int] = None) -> str:
        """Return `base`, or `base 2`, `base 3`, … so the NOT NULL UNIQUE name
        constraint never trips (which would otherwise raise on save/rename)."""
        if exclude_id is not None:
            rows = conn.execute(
                "SELECT name FROM track_profiles WHERE id != ?", (exclude_id,)
            ).fetchall()
        else:
            rows = conn.execute("SELECT name FROM track_profiles").fetchall()
        taken = {r["name"] for r in rows}
        if base not in taken:
            return base
        n = 2
        while f"{base} {n}" in taken:
            n += 1
        return f"{base} {n}"
