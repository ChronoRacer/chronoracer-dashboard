"""
DriveStore — every value the car produces, kept locally in SQLite, one drive at
a time. The full-rate record for analysis (the 5-s CSV is only a trend log).

  drives      (id, car, started_at, ended_at)          one row per drive
  channels    (key, label, unit, source)                 from the channel registry
  samples     (drive_id, ts, key, value)                 bus "sensor/<key>" values
  raw_replies (drive_id, ts, module, request, hex)       every raw reply from the car

Raw replies are kept next to the decoded values so a later calibration (wheel
speed scale, pedal span, brake pressure units) can be re-applied to old drives.

What a drive is: the time the car answers over OBD. A drive opens when the
car's data link comes up (event/obd_status connected) and closes once it has
been down for IDLE_SECS — so a brief adapter hiccup doesn't split a drive, and
other sources talking while the car is off (a GPS logger reporting "no fix" 25
times a second) never open one. Values arriving outside a drive are dropped.

Kept small and safe on an SD card:
  • a value that hasn't changed is stored at most once per HEARTBEAT_SECS
    (exports forward-fill, so nothing is lost); raw replies are all kept
  • writes are batched into one WAL transaction per FLUSH_SECS — a power cut
    costs at most that much
  • recording pauses (and says so once) while free space is below MIN_FREE_MB,
    and resumes by itself
  • a failed write (locked or full database) is logged and skipped; the writer
    thread never dies of it
  • the in-memory queue is bounded; a stalled writer drops, it doesn't grow
  • drives left open by a crash or power cut are closed at the next start
"""

import os
import queue
import shutil
import sqlite3
import threading
import time
from typing import Optional

IDLE_SECS = 120.0
FLUSH_SECS = 1.0
HEARTBEAT_SECS = 1.0
MIN_FREE_MB = 300
DISK_CHECK_SECS = 30.0
QUEUE_MAX = 200_000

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
    con = sqlite3.connect(path, check_same_thread=False, timeout=5.0)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.executescript(_SCHEMA)
    return con


def close_dangling(con: sqlite3.Connection) -> int:
    """Close drives a crash or power cut left open, at their last recorded value."""
    rows = con.execute("SELECT id, started_at FROM drives WHERE ended_at IS NULL").fetchall()
    for did, started in rows:
        last = max(x for x in (
            started,
            con.execute("SELECT MAX(ts) FROM samples WHERE drive_id=?", (did,)).fetchone()[0],
            con.execute("SELECT MAX(ts) FROM raw_replies WHERE drive_id=?", (did,)).fetchone()[0],
        ) if x is not None)
        con.execute("UPDATE drives SET ended_at=? WHERE id=?", (last, did))
    con.commit()
    return len(rows)


class DriveStore:
    def __init__(self, bus, path: str, car: str, channels: Optional[list] = None,
                 idle_secs: float = IDLE_SECS, flush_secs: float = FLUSH_SECS,
                 heartbeat_secs: float = HEARTBEAT_SECS, min_free_mb: float = MIN_FREE_MB,
                 trigger_topic: str = "event/obd_status", clock=time.time,
                 free_bytes=None, queue_max: int = QUEUE_MAX):
        self._bus = bus
        self._path = path
        self._car = car
        self._channels = channels or []
        self._idle = idle_secs
        self._flush = flush_secs
        self._heartbeat = heartbeat_secs
        self._min_free = min_free_mb * 1024 * 1024
        self._trigger = trigger_topic
        self._clock = clock
        self._free_bytes = free_bytes or self._disk_free
        self._q: "queue.Queue[tuple]" = queue.Queue(maxsize=queue_max)
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self.drive_id: Optional[int] = None
        self._last_ts = 0.0
        self._link_up = False
        self._down_since: Optional[float] = None
        self._last_rec: dict = {}            # key → (value, ts) last stored in this drive
        self._paused = False                 # low disk space
        self._next_disk_check = 0.0
        self.dropped = 0                     # queue overflow count
        self._last_err_log = -1e9

    # ── bus side (any thread): just enqueue ────────────────────────────────
    def _put(self, item) -> None:
        try:
            self._q.put_nowait(item)
        except queue.Full:
            self.dropped += 1

    def _on_sensor(self, topic: str, value) -> None:
        try:
            self._put(("s", self._clock(), topic[len("sensor/"):], float(value)))
        except (TypeError, ValueError):
            pass

    def _on_raw(self, topic: str, data) -> None:
        if isinstance(data, dict):
            self._put(("r", self._clock(), str(data.get("module", "")),
                       str(data.get("request", "")), str(data.get("hex", ""))))

    def _on_link(self, topic: str, data) -> None:
        if isinstance(data, dict) and isinstance(data.get("connected"), bool):
            self._put(("l", self._clock(), data["connected"]))

    def start(self) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(self._path)), exist_ok=True)
        self._running = True
        self._bus.subscribe_prefix("sensor/", self._on_sensor)
        self._bus.subscribe("obd/raw", self._on_raw)
        self._bus.subscribe(self._trigger, self._on_link)
        self._thread = threading.Thread(target=self._run, name="DriveStore", daemon=True)
        self._thread.start()
        print(f"[drives] recording drives -> {self._path}")

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=3.0)

    # ── writer thread ─────────────────────────────────────────────────────
    def _run(self) -> None:
        try:
            con = connect(self._path)
            con.executemany("INSERT OR REPLACE INTO channels(key, label, unit, source) VALUES (?,?,?,?)",
                            [(c["key"], c.get("label"), c.get("unit"), c.get("source")) for c in self._channels])
            con.commit()
            n = close_dangling(con)
            if n:
                print(f"[drives] closed {n} drive(s) left open by the last run")
        except (sqlite3.Error, OSError) as e:
            print(f"[drives] cannot open {self._path}: {e} — not recording")
            return
        try:
            while self._running:
                time.sleep(self._flush)
                self._safe_flush(con)
            self._safe_flush(con)
            try:
                self._end_drive(con, self._last_ts)
            except (sqlite3.Error, OSError) as e:
                print(f"[drives] closing drive failed: {e}")
        finally:
            con.close()

    def _safe_flush(self, con) -> None:
        try:
            self.flush(con)
        except (sqlite3.Error, OSError) as e:
            try:
                con.rollback()
            except sqlite3.Error:
                pass
            now = self._clock()
            if now - self._last_err_log > 60:
                print(f"[drives] write failed ({e}) — batch skipped, still running")
                self._last_err_log = now

    def _disk_free(self) -> int:
        return shutil.disk_usage(os.path.dirname(os.path.abspath(self._path))).free

    def _check_disk(self) -> None:
        now = self._clock()
        if now < self._next_disk_check:
            return
        self._next_disk_check = now + DISK_CHECK_SECS
        low = self._free_bytes() < self._min_free
        if low and not self._paused:
            print(f"[drives] less than {self._min_free // 2**20} MB free — recording paused")
        elif self._paused and not low:
            print("[drives] disk space back — recording resumed")
        self._paused = low

    def flush(self, con: sqlite3.Connection) -> int:
        """Write everything queued in one transaction; open/close drives on the
        car's data link."""
        items = []
        while True:
            try:
                items.append(self._q.get_nowait())
            except queue.Empty:
                break
        self._check_disk()
        samples, raws = [], []
        for it in items:
            kind, ts = it[0], it[1]
            if kind == "l":
                self._link_up = it[2]
                if self._link_up:
                    self._down_since = None
                    if self.drive_id is None and not self._paused:
                        self._open_drive(con, ts)
                elif self._down_since is None:
                    self._down_since = ts
                continue
            if self.drive_id is None or self._paused:
                continue                                  # outside a drive: not recorded
            self._last_ts = max(self._last_ts, ts)
            if kind == "s":
                key, val = it[2], it[3]
                last = self._last_rec.get(key)
                if last is not None and last[0] == val and ts - last[1] < self._heartbeat:
                    continue                              # unchanged and recently stored
                self._last_rec[key] = (val, ts)
                samples.append((self.drive_id, ts, key, val))
            else:
                raws.append((self.drive_id, ts, it[2], it[3], it[4]))
        if samples:
            con.executemany("INSERT INTO samples(drive_id, ts, key, value) VALUES (?,?,?,?)", samples)
        if raws:
            con.executemany("INSERT INTO raw_replies(drive_id, ts, module, request, hex) VALUES (?,?,?,?,?)", raws)
        if samples or raws:
            con.commit()
        # the link has been down long enough → the drive is over
        if (self.drive_id is not None and not self._link_up and self._down_since is not None
                and self._clock() - self._down_since > self._idle):
            self._end_drive(con, self._last_ts or self._down_since)
        return len(items)

    def _open_drive(self, con, ts: float) -> None:
        self.drive_id = con.execute("INSERT INTO drives(car, started_at) VALUES (?,?)",
                                    (self._car, ts)).lastrowid
        con.commit()
        self._last_rec = {}
        self._last_ts = ts
        print(f"[drives] drive {self.drive_id} started")

    def _end_drive(self, con, ended_at: float) -> None:
        if self.drive_id is None:
            return
        con.execute("UPDATE drives SET ended_at=? WHERE id=?", (ended_at, self.drive_id))
        con.commit()
        print(f"[drives] drive {self.drive_id} ended")
        self.drive_id = None
