"""
DriveStore — every value the car produces, kept locally in SQLite, one drive at
a time. Replaces "one CSV row every 5 s" as the full-rate record for analysis.

  drives      (id, car, started_at, ended_at)          one row per drive
  channels    (key, label, unit, source)                 from sensor_catalog
  samples     (drive_id, ts, key, value)                 every bus "sensor/<key>" value
  raw_replies (drive_id, ts, module, request, hex)       every raw reply from the car

Raw replies are kept next to the decoded values so a later calibration (wheel
speed scale, pedal span, brake pressure units) can be re-applied to old drives.

A drive starts with the first sample and ends after IDLE_SECS without any —
car switched off, adapter pulled. Writes are queued and committed in one
transaction per second (WAL mode) so the SD card sees few, larger writes and
a power cut loses at most the last second, never the file.

Bus inputs: "sensor/<key>" (float) from every source, and "obd/raw"
({"module", "request", "hex"}) from the poll service.
"""

import os
import queue
import sqlite3
import threading
import time
from typing import Optional

IDLE_SECS = 120.0
FLUSH_SECS = 1.0

_SCHEMA = """
CREATE TABLE IF NOT EXISTS drives (
    id         INTEGER PRIMARY KEY,
    car        TEXT NOT NULL,
    started_at REAL NOT NULL,
    ended_at   REAL
);
CREATE TABLE IF NOT EXISTS channels (
    key    TEXT PRIMARY KEY,
    label  TEXT,
    unit   TEXT,
    source TEXT
);
CREATE TABLE IF NOT EXISTS samples (
    drive_id INTEGER NOT NULL REFERENCES drives(id),
    ts       REAL    NOT NULL,
    key      TEXT    NOT NULL,
    value    REAL    NOT NULL
);
CREATE INDEX IF NOT EXISTS samples_drive_key_ts ON samples(drive_id, key, ts);
CREATE TABLE IF NOT EXISTS raw_replies (
    drive_id INTEGER NOT NULL REFERENCES drives(id),
    ts       REAL    NOT NULL,
    module   TEXT    NOT NULL,
    request  TEXT    NOT NULL,
    hex      TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS raw_drive_ts ON raw_replies(drive_id, ts);
"""


def connect(path: str) -> sqlite3.Connection:
    con = sqlite3.connect(path, check_same_thread=False)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.executescript(_SCHEMA)
    return con


class DriveStore:
    def __init__(self, bus, path: str, car: str, channels: Optional[list] = None,
                 idle_secs: float = IDLE_SECS, flush_secs: float = FLUSH_SECS,
                 clock=time.time):
        self._bus = bus
        self._path = path
        self._car = car
        self._channels = channels or []
        self._idle = idle_secs
        self._flush = flush_secs
        self._clock = clock
        self._q: "queue.Queue[tuple]" = queue.Queue()
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self.drive_id: Optional[int] = None
        self._last_ts = 0.0

    # ── bus side (any thread): just enqueue ────────────────────────────────
    def _on_sensor(self, topic: str, value) -> None:
        try:
            self._q.put(("s", self._clock(), topic[len("sensor/"):], float(value)))
        except (TypeError, ValueError):
            pass

    def _on_raw(self, topic: str, data) -> None:
        if isinstance(data, dict):
            self._q.put(("r", self._clock(), str(data.get("module", "")),
                         str(data.get("request", "")), str(data.get("hex", ""))))

    def start(self) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(self._path)), exist_ok=True)
        self._running = True
        self._bus.subscribe_prefix("sensor/", self._on_sensor)
        self._bus.subscribe("obd/raw", self._on_raw)
        self._thread = threading.Thread(target=self._run, name="DriveStore", daemon=True)
        self._thread.start()
        print(f"[drives] recording every value -> {self._path}")

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=3.0)

    # ── writer thread ─────────────────────────────────────────────────────
    def _run(self) -> None:
        con = connect(self._path)
        con.executemany("INSERT OR REPLACE INTO channels(key, label, unit, source) VALUES (?,?,?,?)",
                        [(c["key"], c.get("label"), c.get("unit"), c.get("source")) for c in self._channels])
        con.commit()
        try:
            while self._running:
                time.sleep(self._flush)
                self.flush(con)
            self.flush(con)
            self._end_drive(con, self._last_ts)
        finally:
            con.close()

    def flush(self, con: sqlite3.Connection) -> int:
        """Write everything queued in one transaction; split drives on idle gaps."""
        items = []
        while True:
            try:
                items.append(self._q.get_nowait())
            except queue.Empty:
                break
        samples, raws = [], []
        for it in items:
            ts = it[1]
            if self.drive_id is not None and ts - self._last_ts > self._idle:
                self._write(con, samples, raws)
                samples, raws = [], []
                self._end_drive(con, self._last_ts)
            if self.drive_id is None:
                self.drive_id = con.execute("INSERT INTO drives(car, started_at) VALUES (?,?)",
                                            (self._car, ts)).lastrowid
                print(f"[drives] drive {self.drive_id} started")
            self._last_ts = ts
            if it[0] == "s":
                samples.append((self.drive_id, ts, it[2], it[3]))
            else:
                raws.append((self.drive_id, ts, it[2], it[3], it[4]))
        self._write(con, samples, raws)
        # nothing arrived for a while → close the drive now, not at the next sample
        if self.drive_id is not None and self._clock() - self._last_ts > self._idle:
            self._end_drive(con, self._last_ts)
        return len(items)

    def _write(self, con, samples, raws) -> None:
        if samples:
            con.executemany("INSERT INTO samples(drive_id, ts, key, value) VALUES (?,?,?,?)", samples)
        if raws:
            con.executemany("INSERT INTO raw_replies(drive_id, ts, module, request, hex) VALUES (?,?,?,?,?)", raws)
        con.commit()

    def _end_drive(self, con, ended_at: float) -> None:
        if self.drive_id is None:
            return
        con.execute("UPDATE drives SET ended_at=? WHERE id=?", (ended_at, self.drive_id))
        con.commit()
        print(f"[drives] drive {self.drive_id} ended")
        self.drive_id = None
