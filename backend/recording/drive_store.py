"""
DriveStore — every value the car produces, kept locally in SQLite, one drive at
a time. The full-rate record for analysis (the 5-s CSV is only a trend log).

  drives      (id, car, started_at, ended_at,            one row per drive (session)
               kind, track_id, track_name)
  channels    (key, label, unit, source)                 from the channel registry
  samples     (drive_id, ts, key, value)                 bus "sensor/<key>" values
  raw_replies (drive_id, ts, module, request, hex)       every raw reply from the car
  laps        (drive_id, lap_num, lap_time, sectors,     event/lap_completed of the drive
               valid, ended_at, certain)                 (sectors: JSON list, null = missed;
                                                         certain 0: the line crossing is in doubt)

Raw replies are kept next to the decoded values so a later calibration (wheel
speed scale, pedal span, brake pressure units) can be re-applied to old drives.
Laps don't copy any samples: their times point into the drive's samples.

What a drive is: a session (backend/sessions/) — begin(info) when the driver
enters a mode (kind "drive"/"race", the car, the track), end() when they leave
it. Both go through the same queue as the values, so a value lands in the
session it was published in. trigger_topic=None records those sessions only.
With a trigger topic (the default — what the app did before sessions) drives
also open on their own when the car's data link comes up (event/obd_status
connected) and close once it has been down for IDLE_SECS — so a brief adapter
hiccup doesn't split a drive, and other sources talking while the car is off
(a GPS logger reporting "no fix" 25 times a second) never open one; an
explicit session takes over from such a drive and outlives the link. Values
arriving outside a drive are dropped.

values=False keeps the sessions and their laps only — what the Sessions
screen shows — and writes no value, raw reply or channel.

Files written before sessions existed are upgraded in place on the first open
(the new columns are added, the laps table created; nothing is rewritten).

Kept small and safe on an SD card:
  • a value that hasn't changed is stored at most once per HEARTBEAT_SECS
    (exports forward-fill, so nothing is lost); raw replies are all kept
  • writes are batched into one WAL transaction per FLUSH_SECS — a power cut
    costs at most that much
  • recording pauses (and says so once) while free space is below MIN_FREE_MB,
    and resumes by itself
  • a failed write (locked or full database) is logged and skipped; the writer
    thread never dies of it
  • the in-memory queue is bounded; a stalled writer drops values, it doesn't
    grow (a session's begin/end and its laps are never dropped)
  • drives left open by a crash or power cut are closed at the next start
"""

import json
import math
import os
import queue
import shutil
import sqlite3
import threading
import time
from typing import Optional

from backend.sessions.model import SessionInfo
import logging

log = logging.getLogger(__name__)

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
    ended_at   REAL,
    kind       TEXT,
    track_id   TEXT,
    track_name TEXT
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
CREATE TABLE IF NOT EXISTS laps (
    drive_id INTEGER NOT NULL REFERENCES drives(id),
    lap_num  INTEGER NOT NULL,
    lap_time REAL    NOT NULL,
    sectors  TEXT    NOT NULL,
    valid    INTEGER NOT NULL,
    ended_at REAL    NOT NULL,
    certain  INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS laps_drive ON laps(drive_id, lap_num);
"""
# Columns added since a file may have been written: the session columns of
# `drives` (files from before sessions) and `laps.certain`.
_ADDED_COLUMNS = (("drives", "kind", "TEXT"), ("drives", "track_id", "TEXT"), ("drives", "track_name", "TEXT"),
                  ("laps", "certain", "INTEGER NOT NULL DEFAULT 1"))


def connect(path: str) -> sqlite3.Connection:
    con = sqlite3.connect(path, check_same_thread=False, timeout=5.0)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.executescript(_SCHEMA)
    _add_columns(con)
    return con


def _add_columns(con: sqlite3.Connection) -> None:
    """ALTER TABLE … ADD COLUMN only edits the schema — old rows stay as they
    are and read the default there (NULL: an automatic drive, no track; a lap
    is certain)."""
    have: dict[str, set] = {}
    for table, name, decl in _ADDED_COLUMNS:
        if table not in have:
            have[table] = {row[1] for row in con.execute(f"PRAGMA table_info({table})")}
        if name not in have[table]:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
    con.commit()


def delete_drives(con: sqlite3.Connection, ids) -> None:
    """Delete these drives and everything recorded in them (values, raw
    replies, laps), in one transaction. The file does not shrink: SQLite
    reuses the freed pages for the next drives."""
    have = {name for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    tables = [t for t in ("samples", "raw_replies", "laps") if t in have]
    with con:
        for did in ids:
            for table in tables:
                con.execute(f"DELETE FROM {table} WHERE drive_id=?", (did,))
            con.execute("DELETE FROM drives WHERE id=?", (did,))


def close_dangling(con: sqlite3.Connection) -> int:
    """Close drives a crash or power cut left open, at their last recorded value."""
    rows = con.execute("SELECT id, started_at FROM drives WHERE ended_at IS NULL").fetchall()
    for did, started in rows:
        last = max(x for x in (
            started,
            con.execute("SELECT MAX(ts) FROM samples WHERE drive_id=?", (did,)).fetchone()[0],
            con.execute("SELECT MAX(ts) FROM raw_replies WHERE drive_id=?", (did,)).fetchone()[0],
            con.execute("SELECT MAX(ended_at) FROM laps WHERE drive_id=?", (did,)).fetchone()[0],
        ) if x is not None)
        con.execute("UPDATE drives SET ended_at=? WHERE id=?", (last, did))
    con.commit()
    return len(rows)


class DriveStore:
    """SessionRecorder (begin/end) for the full-rate record; with a trigger
    topic also the automatic drives of before (see the module docstring)."""

    def __init__(self, bus, path: str, car: str, channels: Optional[list] = None,
                 idle_secs: float = IDLE_SECS, flush_secs: float = FLUSH_SECS,
                 heartbeat_secs: float = HEARTBEAT_SECS, min_free_mb: float = MIN_FREE_MB,
                 trigger_topic: Optional[str] = "event/obd_status", clock=time.time,
                 free_bytes=None, queue_max: int = QUEUE_MAX, values: bool = True):
        self._bus = bus
        self._path = path
        self._car = car
        self._channels = channels or []
        self._idle = idle_secs
        self._flush = flush_secs
        self._heartbeat = heartbeat_secs
        self._min_free = min_free_mb * 1024 * 1024
        self._trigger = trigger_topic
        self._values = values
        self._clock = clock
        self._free_bytes = free_bytes or self._disk_free
        # Unbounded so session events always fit; values are bounded by _queue_max.
        self._q: "queue.Queue[tuple]" = queue.Queue()
        self._queue_max = queue_max
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self.drive_id: Optional[int] = None
        self._explicit = False               # the open drive is a session begun with begin()
        self._last_ts = 0.0
        self._link_up = False
        self._down_since: Optional[float] = None
        self._last_rec: dict = {}            # key → (value, ts) last stored in this drive
        self._paused = False                 # low disk space
        self._next_disk_check = 0.0
        self.dropped = 0                     # queue overflow count
        self._last_err_log = -1e9

    # ── SessionRecorder (any thread): queued, so values keep their session ──
    def begin(self, info: SessionInfo) -> None:
        """Open a drive for this session (an open one is closed first)."""
        self._q.put(("b", self._clock(), info))

    def end(self) -> None:
        """Close the session's drive (an automatic drive follows the link instead)."""
        self._q.put(("e", self._clock()))

    # ── bus side (any thread): just enqueue ────────────────────────────────
    def _put(self, item) -> None:
        if self._q.qsize() >= self._queue_max:
            self.dropped += 1
        else:
            self._q.put(item)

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
            self._q.put(("l", self._clock(), data["connected"]))

    def _on_lap(self, topic: str, data) -> None:
        lap = _lap_row(data)
        if lap is not None:
            self._q.put(("lap", self._clock()) + lap)

    def _topics(self) -> list:
        topics = [("event/lap_completed", self._on_lap)]
        if self._values:
            topics.append(("obd/raw", self._on_raw))
        if self._trigger:
            topics.append((self._trigger, self._on_link))
        return topics

    def start(self) -> None:
        os.makedirs(os.path.dirname(os.path.abspath(self._path)), exist_ok=True)
        self._running = True
        if self._values:
            self._bus.subscribe_prefix("sensor/", self._on_sensor)
        for topic, callback in self._topics():
            self._bus.subscribe(topic, callback)
        self._thread = threading.Thread(target=self._run, name="DriveStore", daemon=True)
        self._thread.start()
        what = f"drives (opened by {self._trigger})" if self._trigger else "sessions"
        kept = "every value" if self._values else "laps only"
        log.info(f"[drives] recording {what}, {kept} -> {self._path}")

    def stop(self) -> None:
        if self._thread is not None:
            if self._values:
                self._bus.unsubscribe_prefix("sensor/", self._on_sensor)
            for topic, callback in self._topics():
                self._bus.unsubscribe(topic, callback)
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=3.0)

    # ── writer thread ─────────────────────────────────────────────────────
    def _run(self) -> None:
        try:
            con = connect(self._path)
            if self._values:
                con.executemany("INSERT OR REPLACE INTO channels(key, label, unit, source) VALUES (?,?,?,?)",
                                [(c["key"], c.get("label"), c.get("unit"), c.get("source")) for c in self._channels])
                con.commit()
            n = close_dangling(con)
            if n:
                log.info(f"[drives] closed {n} drive(s) left open by the last run")
        except (sqlite3.Error, OSError) as e:
            log.warning(f"[drives] cannot open {self._path}: {e} — not recording")
            return
        try:
            while self._running:
                time.sleep(self._flush)
                self._safe_flush(con)
            self._safe_flush(con)
            try:
                # a session still open at shutdown ended now; an automatic
                # drive at its last value, as always
                self._end_drive(con, self._clock() if self._explicit else self._last_ts)
            except (sqlite3.Error, OSError) as e:
                log.warning(f"[drives] closing drive failed: {e}")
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
                log.warning(f"[drives] write failed ({e}) — batch skipped, still running")
                self._last_err_log = now

    def _disk_free(self) -> int:
        return shutil.disk_usage(os.path.dirname(os.path.abspath(self._path))).free

    def _check_disk(self) -> None:
        now = self._clock()
        if not self._values or now < self._next_disk_check:    # sessions and laps are kept on a full disk too
            return
        self._next_disk_check = now + DISK_CHECK_SECS
        low = self._free_bytes() < self._min_free
        if low and not self._paused:
            log.info(f"[drives] less than {self._min_free // 2**20} MB free — recording paused")
        elif self._paused and not low:
            log.info("[drives] disk space back — recording resumed")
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
        samples, raws, laps = [], [], []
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
            if kind == "b":
                # A session is a few rows: opened even on low disk space, so
                # its start, end and laps are kept while the values pause.
                self._end_drive(con, ts)
                self._open_drive(con, ts, it[2])
                continue
            if kind == "e":
                if self._explicit:
                    self._end_drive(con, ts)
                continue
            if kind == "lap":
                if self.drive_id is not None:
                    laps.append((self.drive_id,) + it[2:] + (ts,))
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
        if laps:
            con.executemany("INSERT INTO laps(drive_id, lap_num, lap_time, sectors, valid, certain, ended_at) "
                            "VALUES (?,?,?,?,?,?,?)", laps)
        if samples or raws or laps:
            con.commit()
        # the link has been down long enough → the (automatic) drive is over
        if (self.drive_id is not None and not self._explicit and not self._link_up
                and self._down_since is not None and self._clock() - self._down_since > self._idle):
            self._end_drive(con, self._last_ts or self._down_since)
        return len(items)

    def _open_drive(self, con, ts: float, info: Optional[SessionInfo] = None) -> None:
        if info is None:
            row = (self._car, ts, None, None, None)
        else:
            row = (info.car or self._car, ts, info.kind, info.track_id, info.track_name)
        self.drive_id = con.execute(
            "INSERT INTO drives(car, started_at, kind, track_id, track_name) VALUES (?,?,?,?,?)",
            row).lastrowid
        con.commit()
        self._explicit = info is not None
        self._last_rec = {}
        self._last_ts = ts
        what = f"session {self.drive_id} ({info.kind})" if info else f"drive {self.drive_id}"
        log.info(f"[drives] {what} started")

    def _end_drive(self, con, ended_at: float) -> None:
        if self.drive_id is None:
            return
        con.execute("UPDATE drives SET ended_at=? WHERE id=?", (ended_at, self.drive_id))
        con.commit()
        log.info(f"[drives] drive {self.drive_id} ended")
        self.drive_id = None
        self._explicit = False


def _lap_row(data) -> Optional[tuple]:
    """event/lap_completed -> (lap_num, lap_time, sectors JSON, valid, certain),
    or None when the event is malformed. Sectors: numbers, null for a missed
    gate. An event without `certain` (an older timer) is a certain lap."""
    if not isinstance(data, dict):
        return None
    try:
        lap_num = int(data["lap_num"])
        lap_time = float(data["lap_time"])
    except (KeyError, TypeError, ValueError):
        return None
    sectors = data.get("sectors", [])
    if not math.isfinite(lap_time) or lap_time <= 0 or not isinstance(sectors, (list, tuple)):
        return None
    clean = [float(x) if isinstance(x, (int, float)) and not isinstance(x, bool)
             and math.isfinite(x) else None for x in sectors]
    return (lap_num, lap_time, json.dumps(clean), int(bool(data.get("valid"))),
            int(data.get("certain", True) is not False))
