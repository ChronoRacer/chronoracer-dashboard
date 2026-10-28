"""
RawSampleRecorder — every sensor value published on the bus during a
session, as it arrives, to that session's own CSV: sensor, timestamp (Pi
clock, s), value. Nothing is skipped (the drive store keeps an unchanged
value at most once a second); meant for test drives that check every channel
really updates.

A SessionRecorder (backend/sessions/): begin(info) starts a new file
<directory>/sesja_<YYYY-mm-dd_HHMMSS>_<kind>.csv, end() closes it, and
nothing is written between sessions. Writes are buffered and flushed about
once a second by a writer thread, never on the publisher's thread; opening
and closing files go through the same queue as the samples, so every sample
lands in the file of the session it was published in.
"""
import csv
import os
import queue
import re
import threading
import time
from typing import Optional

from backend.sessions.model import SessionInfo
import logging

log = logging.getLogger(__name__)

QUEUE_MAX = 200_000


class RawSampleRecorder:
    def __init__(self, bus, directory: str, clock=time.time, queue_max: int = QUEUE_MAX):
        self._bus, self._dir, self._clock = bus, directory, clock
        # Unbounded so a session's open/close always fits; samples stop at queue_max.
        self._q: queue.Queue = queue.Queue()
        self._queue_max = queue_max
        self._recording = False              # a session is open: samples are queued
        self._running = False
        self._thread = None
        self._issued: set = set()            # file names handed out by this process
        self.path: Optional[str] = None      # the open session's file
        self.dropped = 0

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(target=self._run, name="raw-recorder", daemon=True)
        self._thread.start()
        self._bus.subscribe_prefix("sensor/", self._on_sample)
        log.info(f"[raw-recorder] every sensor sample of a session → {self._dir}/sesja_*.csv")

    def stop(self) -> None:
        self._bus.unsubscribe_prefix("sensor/", self._on_sample)
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=3)

    # ── SessionRecorder ──────────────────────────────────────────────────────

    def begin(self, info: SessionInfo) -> None:
        """A new file for this session (an open one is closed first)."""
        self.path = self._new_path(info.kind)
        self._q.put(("open", self.path))
        self._recording = True

    def end(self) -> None:
        self._recording = False
        self.path = None
        self._q.put(("close",))

    def _new_path(self, kind: str) -> str:
        stamp = time.strftime("%Y-%m-%d_%H%M%S", time.localtime(self._clock()))
        base = os.path.join(self._dir, f"sesja_{stamp}_{re.sub(r'[^A-Za-z0-9_-]', '', kind) or 'sesja'}")
        path, n = base + ".csv", 1
        while path in self._issued or os.path.exists(path):   # two sessions in one second
            n += 1
            path = f"{base}_{n}.csv"
        self._issued.add(path)
        return path

    # ── bus side (publisher's thread): just enqueue ─────────────────────────

    def _on_sample(self, topic, value) -> None:
        if not self._recording:
            return
        if self._q.qsize() >= self._queue_max:
            self.dropped += 1
            return
        self._q.put(("s", topic[len("sensor/"):], self._clock(), value))

    # ── writer thread ────────────────────────────────────────────────────────

    def _run(self) -> None:
        f = writer = None
        last_flush = time.monotonic()
        try:
            while self._running or not self._q.empty():
                try:
                    item = self._q.get(timeout=0.2)
                except queue.Empty:
                    item = None
                if item is not None and item[0] == "s":
                    if writer is not None:
                        _, key, ts, value = item
                        writer.writerow([key, f"{ts:.3f}", value])
                elif item is not None:                        # open / close
                    if f is not None:
                        f.close()
                        f = writer = None
                    if item[0] == "open":
                        f, writer = self._open(item[1])
                if f is not None and time.monotonic() - last_flush >= 1.0:
                    f.flush()
                    last_flush = time.monotonic()
        finally:
            if f is not None:
                f.close()

    @staticmethod
    def _open(path: str):
        try:
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            f = open(path, "a", newline="")
        except OSError as e:
            log.warning(f"[raw-recorder] cannot write {path}: {e} — this session's samples are not kept")
            return None, None
        writer = csv.writer(f)
        if f.tell() == 0:
            writer.writerow(["sensor", "timestamp", "value"])
        return f, writer
