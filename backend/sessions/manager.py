"""
SessionManager — the one place a session starts and ends. A mode calls
begin() when the driver enters it and end() when they leave (or the app
closes); every SessionRecorder (the SQLite drive record, the raw CSV) starts
and stops with it, so they always agree on what one session is.

A recorder that fails is logged and skipped: losing the CSV must not lose the
drive record, and a broken recorder must never keep the driver in a mode.
"""
import threading
import time
from typing import Callable, Optional, Sequence

from backend.sessions.model import SessionInfo
from backend.sessions.contracts import SessionRecorder
import logging

log = logging.getLogger(__name__)


class SessionManager:
    def __init__(self, recorders: Sequence[SessionRecorder],
                 clock: Callable[[], float] = time.time):
        self._recorders = list(recorders)
        self._clock = clock
        self._lock = threading.RLock()
        self._active: Optional[SessionInfo] = None
        self._started_at: Optional[float] = None

    @property
    def active(self) -> Optional[SessionInfo]:
        with self._lock:
            return self._active

    @property
    def started_at(self) -> Optional[float]:
        """Wall-clock start of the running session, None between sessions."""
        with self._lock:
            return self._started_at

    def begin(self, info: SessionInfo) -> None:
        """Start a session on every recorder; a running one ends first."""
        with self._lock:
            if self._active is not None:
                self.end()
            self._active, self._started_at = info, self._clock()
            for recorder in self._recorders:
                self._call(recorder, "begin", info)

    def end(self) -> Optional[SessionInfo]:
        """End the running session on every recorder and return it (None
        when there is none — ending twice is harmless)."""
        with self._lock:
            info = self._active
            if info is None:
                return None
            for recorder in self._recorders:
                self._call(recorder, "end")
            self._active = self._started_at = None
            return info

    @staticmethod
    def _call(recorder: SessionRecorder, method: str, *args) -> None:
        try:
            getattr(recorder, method)(*args)
        except Exception as e:
            log.warning(f"[sessions] {type(recorder).__name__}.{method} failed: {e}")
