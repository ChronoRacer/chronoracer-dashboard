"""
SessionRepository — the saved sessions as the Sessions screen shows them.

SqliteSessionRepository reads the drive store's file
(backend/recording/drive_store.py, obd_logs/drives.db). Stateless: every
call opens the file and closes it again. list() and laps() open it
read-only, so they never create, migrate or lock anything the recorder is
writing on its own thread, and always see the latest committed state. Files
from before sessions existed (no kind/track columns, no laps table) read as
drives without laps; a missing or unreadable file is an empty list.

Two calls write. delete(): the driver deletes a session for good from
Sesje. rename_track(): a track renamed in Tory gives its sessions the new
name. count_on_track() and track_ids() serve the track screens: a session
points to its track by the track's id.
"""
from __future__ import annotations      # `list` is a method name here: annotations stay unevaluated

import json
import os
import pathlib
import sqlite3
from typing import Optional

from backend.recording.drive_store import delete_drives
from backend.sessions.model import LapRecord, SessionSummary
import logging

log = logging.getLogger(__name__)


class SqliteSessionRepository:
    def __init__(self, path: str):
        self._path = path

    def list(self, limit: int = 200) -> list[SessionSummary]:
        def query(con: sqlite3.Connection) -> list[SessionSummary]:
            cols = _columns(con, "drives")
            if not cols:
                return []
            kind = "COALESCE(d.kind, 'drive')" if "kind" in cols else "'drive'"
            track = "d.track_name" if "track_name" in cols else "NULL"
            lap_cols = _columns(con, "laps")
            # The best lap as sessions.model.best_lap() picks it: certain laps only.
            certain = " AND l.certain" if "certain" in lap_cols else ""
            laps = ("(SELECT COUNT(*) FROM laps l WHERE l.drive_id = d.id), "
                    f"(SELECT MIN(l.lap_time) FROM laps l WHERE l.drive_id = d.id{certain})"
                    if lap_cols else "0, NULL")
            values = ("EXISTS (SELECT 1 FROM samples s WHERE s.drive_id = d.id)"
                      if _columns(con, "samples") else "0")
            rows = con.execute(
                f"SELECT d.id, {kind}, d.car, {track}, d.started_at, d.ended_at, {laps}, {values} "
                "FROM drives d ORDER BY d.started_at DESC, d.id DESC LIMIT ?", (limit,))
            return [SessionSummary(*row[:-1], bool(row[-1])) for row in rows]
        return self._read(query)

    def laps(self, session_id: int) -> list[LapRecord]:
        def query(con: sqlite3.Connection) -> list[LapRecord]:
            lap_cols = _columns(con, "laps")
            if not lap_cols:
                return []
            certain = "certain" if "certain" in lap_cols else "1"
            rows = con.execute(f"SELECT lap_num, lap_time, sectors, valid, ended_at, {certain} FROM laps "
                               "WHERE drive_id=? ORDER BY lap_num, ended_at", (session_id,))
            return [LapRecord(num, time, _sectors(sectors), bool(valid), ended, bool(sure))
                    for num, time, sectors, valid, ended, sure in rows]
        return self._read(query)

    def delete(self, session_id: int) -> bool:
        """Delete the session and everything recorded with it; False when the
        file has no such session (a missing file is not created). OSError
        when the file can't be written."""
        if not os.path.isfile(self._path):
            return False
        try:
            con = sqlite3.connect(self._path, timeout=5.0)
            try:
                if not _columns(con, "drives"):
                    return False
                if con.execute("SELECT 1 FROM drives WHERE id=?", (session_id,)).fetchone() is None:
                    return False
                delete_drives(con, [session_id])
                return True
            finally:
                con.close()
        except sqlite3.Error as e:
            raise OSError(f"cannot delete session {session_id} from {self._path}: {e}") from e

    def count_on_track(self, track_id: str) -> int:
        def query(con: sqlite3.Connection) -> int:
            if "track_id" not in _columns(con, "drives"):
                return 0
            return con.execute("SELECT COUNT(*) FROM drives WHERE track_id=?", (track_id,)).fetchone()[0]
        return self._read(query) or 0

    def track_ids(self) -> set[str]:
        def query(con: sqlite3.Connection) -> set[str]:
            if "track_id" not in _columns(con, "drives"):
                return set()
            return {tid for (tid,) in con.execute("SELECT DISTINCT track_id FROM drives WHERE track_id IS NOT NULL")}
        return self._read(query) or set()

    def rename_track(self, track_id: str, name: str) -> int:
        if not os.path.isfile(self._path):
            return 0
        try:
            con = sqlite3.connect(self._path, timeout=5.0)
            try:
                cols = _columns(con, "drives")
                if "track_id" not in cols or "track_name" not in cols:
                    return 0
                with con:
                    return con.execute("UPDATE drives SET track_name=? WHERE track_id=?", (name, track_id)).rowcount
            finally:
                con.close()
        except sqlite3.Error as e:
            raise OSError(f"cannot rename track {track_id} in {self._path}: {e}") from e

    def _read(self, query):
        if not os.path.isfile(self._path):
            return []
        uri = pathlib.Path(self._path).resolve().as_uri() + "?mode=ro"
        try:
            con = sqlite3.connect(uri, uri=True, timeout=2.0)
            try:
                return query(con)
            finally:
                con.close()
        except sqlite3.Error as e:
            log.warning(f"[sessions] cannot read {self._path}: {e}")
            return []


def _columns(con: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}


def _sectors(text: str) -> tuple[Optional[float], ...]:
    """Sector times stored as JSON; anything unreadable is None (one sector)
    or nothing (the whole list)."""
    try:
        values = json.loads(text)
    except (TypeError, ValueError):
        return ()
    if not isinstance(values, list):
        return ()
    return tuple(float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None
                 for v in values)
