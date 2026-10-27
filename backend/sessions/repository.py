"""
SessionRepository — the saved sessions as the Sessions screen shows them.

SqliteSessionRepository reads the drive store's file
(backend/recording/drive_store.py, obd_logs/drives.db). Read-only and
stateless: every call opens the file read-only and closes it again, so it
never creates, migrates or locks anything the recorder is writing on its own
thread, and always sees the latest committed state. Files from before
sessions existed (no kind/track columns, no laps table) read as drives
without laps; a missing or unreadable file is an empty list.
"""
from __future__ import annotations      # `list` is a method name here: annotations stay unevaluated

import json
import os
import pathlib
import sqlite3
from typing import Optional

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
            rows = con.execute(
                f"SELECT d.id, {kind}, d.car, {track}, d.started_at, d.ended_at, {laps} "
                "FROM drives d ORDER BY d.started_at DESC, d.id DESC LIMIT ?", (limit,))
            return [SessionSummary(*row) for row in rows]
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
