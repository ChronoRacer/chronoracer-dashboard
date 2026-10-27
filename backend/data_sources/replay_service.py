"""
ReplayService — loads a session SQLite DB and republishes GPS samples
through the TelemetryBus at configurable speed (N×).

Replays only the gps_* sensor topics — not event/gps_sample, so the lap
timer (backend/timing/, fed per GPS frame) does not time a replay.

Bus events published
────────────────────
  event/replay_started   {}  — once, before the first frame
  event/replay_progress  {session_pct: float, ts_ns: int}  — approx every second
  event/replay_done      {}  — on completion or stop
"""

import os
import sqlite3
import threading
import time
from typing import Optional

from backend.data_bus.telemetry_bus import TelemetryBus
import logging

log = logging.getLogger(__name__)


class ReplayService:
    """Loads a session DB and replays GPS at N× real-time speed."""

    # Channel names we care about → short key for bus publishing
    _GPS_CHANNELS = {
        "gps_latitude":  "latitude",
        "gps_longitude": "longitude",
        "gps_speed":     "speed",
        "gps_heading":   "heading",
        "gps_altitude":  "altitude",
    }

    def __init__(self, bus: TelemetryBus):
        self._bus     = bus
        self._thread: Optional[threading.Thread] = None
        self._running = False

    def load_and_play(self, db_path: str, speed: float = 1.0) -> bool:
        """Start replay from a session DB file. Stops any running replay first."""
        self.stop()
        if not os.path.isfile(db_path):
            log.warning(f"[ReplayService] file not found: {db_path}")
            return False
        self._running = True
        self._thread = threading.Thread(
            target=self._replay_thread,
            args=(db_path, max(0.1, speed)),
            name="ReplayThread",
            daemon=True,
        )
        self._thread.start()
        return True

    def stop(self) -> None:
        """Abort any running replay and wait for the thread to exit."""
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

    @property
    def is_playing(self) -> bool:
        return self._running and self._thread is not None and self._thread.is_alive()

    # ── Internal ──────────────────────────────────────────────────────────────

    def _replay_thread(self, db_path: str, speed: float) -> None:
        try:
            self._do_replay(db_path, speed)
        except Exception as e:
            log.warning(f"[ReplayService] error: {e}")
        finally:
            self._running = False
            self._bus.publish("event/replay_done", {})

    def _do_replay(self, db_path: str, speed: float) -> None:
        uri = f"file:{db_path}?mode=ro"
        con = sqlite3.connect(uri, uri=True, check_same_thread=False)
        try:
            cur = con.cursor()

            # Resolve channel IDs for GPS channels
            names = list(self._GPS_CHANNELS.keys())
            placeholders = ",".join("?" * len(names))
            cur.execute(
                f"SELECT id, name FROM channels WHERE name IN ({placeholders})",
                names,
            )
            ch_rows = cur.fetchall()
        finally:
            con.close()

        if not ch_rows:
            log.info("[ReplayService] no GPS channels in DB — nothing to replay")
            return

        ch_id_to_key: dict[int, str] = {
            ch_id: self._GPS_CHANNELS[name]
            for ch_id, name in ch_rows
            if name in self._GPS_CHANNELS
        }
        ch_ids = list(ch_id_to_key.keys())

        # Re-open read-only to fetch samples (avoid holding connection during sleep)
        con = sqlite3.connect(uri, uri=True, check_same_thread=False)
        try:
            cur = con.cursor()
            placeholders = ",".join("?" * len(ch_ids))
            cur.execute(
                f"SELECT ts_ns, channel_id, value FROM samples "
                f"WHERE channel_id IN ({placeholders}) ORDER BY ts_ns",
                ch_ids,
            )
            rows = cur.fetchall()
        finally:
            con.close()

        if not rows:
            log.info("[ReplayService] no GPS samples found in DB")
            return

        # Group into 100 ms time buckets
        # (lat and lon arrive at nearly the same ts_ns; bucket merges them)
        bucket_ns = 100_000_000
        frames: dict[int, dict[str, float]] = {}
        for ts_ns, ch_id, value in rows:
            bucket = (ts_ns // bucket_ns) * bucket_ns
            key = ch_id_to_key.get(ch_id)
            if key:
                frames.setdefault(bucket, {})[key] = float(value)

        sorted_buckets = sorted(frames.keys())
        total = len(sorted_buckets)
        if total == 0:
            return

        first_ts = sorted_buckets[0]
        last_ts  = sorted_buckets[-1]
        span_ns  = max(last_ts - first_ts, 1)

        log.info(f"[ReplayService] replaying {total} frames at {speed}× speed")

        # Tell the lap-timing service to clear any carried-over state so this
        # replay run starts from a clean slate (lap count, distance, best lap).
        self._bus.publish("event/replay_started", {})

        fix_frame_count  = 0
        last_progress_ts = time.time()
        prev_bucket: Optional[int] = None

        for bucket in sorted_buckets:
            if not self._running:
                break

            frame = frames[bucket]

            # Publish GPS sensor topics
            for key, val in frame.items():
                self._bus.publish(f"sensor/gps_{key}", val)

            # Publish GPS fix event every 5 frames
            fix_frame_count += 1
            if fix_frame_count >= 5:
                fix_frame_count = 0
                self._bus.publish("event/gps_fix", {
                    "fix":     True,
                    "quality": 2,
                    "sats":    8,
                    "hdop":    0.8,
                })

            # Publish replay progress ~once per second
            now = time.time()
            if now - last_progress_ts >= 1.0:
                last_progress_ts = now
                pct = (bucket - first_ts) / span_ns
                self._bus.publish("event/replay_progress", {
                    "session_pct": min(1.0, pct),
                    "ts_ns":       bucket,
                })

            # Sleep to simulate real-time playback at N× speed
            if prev_bucket is not None:
                delta_ns = bucket - prev_bucket
                sleep_s  = (delta_ns / 1e9) / speed
                if sleep_s > 0.0:
                    time.sleep(min(sleep_s, 5.0))  # cap at 5 s to guard against huge gaps

            prev_bucket = bucket

        # Final 100% progress
        self._bus.publish("event/replay_progress", {
            "session_pct": 1.0,
            "ts_ns":       last_ts,
        })
