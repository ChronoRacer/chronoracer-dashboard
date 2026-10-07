"""
SessionRecorder — anything that keeps the data of a session. The full-rate
SQLite record (backend/recording/drive_store.py) and the per-session raw CSV
(backend/recording/raw_sample_recorder.py) are two; SessionManager starts and
ends them together and doesn't care how they store anything.
"""
from typing import Protocol

from backend.sessions.model import SessionInfo


class SessionRecorder(Protocol):
    def begin(self, info: SessionInfo) -> None: ...
    def end(self) -> None: ...
