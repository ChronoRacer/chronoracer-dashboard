"""
PersistentOutbox — disk-backed store-and-forward queue for unsent MQTT telemetry.

Replaces the old in-memory deque so telemetry queued while the car is offline
(4G dropout, no signal) survives an app restart or power loss. Payloads are
appended to a small SQLite DB while disconnected and deleted only once the broker
confirms delivery (PUBACK) on reconnect — so nothing is dropped, and nothing is
double-counted as "sent" before it actually leaves the modem.

This is the *only* thing the car persists locally now: data that has not yet
reached the server. Full session/sensor logging was retired in favour of the
server being the system of record.

Thread-safety: a single connection guarded by an internal lock. Writes happen at
most a few times per second (telemetry cadence), so lock contention is moot.
"""

import json
import os
import sqlite3
import threading
import time


class PersistentOutbox:
    def __init__(self, db_path: str, max_rows: int = 5000):
        self._path = db_path
        self._max  = max(1, int(max_rows))
        self._lock = threading.Lock()

        parent = os.path.dirname(db_path)
        if parent:
            os.makedirs(parent, exist_ok=True)

        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.execute(
            "CREATE TABLE IF NOT EXISTS pending ("
            "  id      INTEGER PRIMARY KEY AUTOINCREMENT,"
            "  ts_ns   INTEGER NOT NULL,"
            "  payload TEXT    NOT NULL"
            ")"
        )
        self._conn.commit()

    def append(self, payload: dict) -> None:
        """Persist one unsent telemetry payload, enforcing the row cap (oldest
        dropped first, mirroring the previous deque(maxlen=...) behaviour)."""
        try:
            blob = json.dumps(payload)
        except Exception:
            return
        with self._lock:
            self._conn.execute(
                "INSERT INTO pending(ts_ns, payload) VALUES(?,?)",
                (time.time_ns(), blob),
            )
            # Keep only the newest _max rows; delete anything older.
            self._conn.execute(
                "DELETE FROM pending WHERE id IN ("
                "  SELECT id FROM pending ORDER BY id DESC LIMIT -1 OFFSET ?"
                ")",
                (self._max,),
            )
            self._conn.commit()

    def peek(self, limit: int) -> list[tuple[int, dict | None]]:
        """Return up to `limit` oldest pending rows as (id, payload). A payload
        of None means a corrupt row that should simply be deleted."""
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, payload FROM pending ORDER BY id ASC LIMIT ?",
                (max(0, int(limit)),),
            ).fetchall()
        out: list[tuple[int, dict | None]] = []
        for rid, blob in rows:
            try:
                out.append((rid, json.loads(blob)))
            except Exception:
                out.append((rid, None))
        return out

    def delete(self, ids: list[int]) -> None:
        if not ids:
            return
        with self._lock:
            self._conn.executemany(
                "DELETE FROM pending WHERE id=?", [(int(i),) for i in ids]
            )
            self._conn.commit()

    def count(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) FROM pending").fetchone()
        return int(row[0]) if row else 0

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass
