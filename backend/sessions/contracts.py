"""
The sessions package's contracts, kept apart from the implementations (the
SQLite record, the CSV, the read side) so the modes and screens never have
to import them.

  SessionRecorder    anything that keeps the data of a session — the
                     full-rate SQLite record (backend/recording/drive_store.py)
                     and the per-session raw CSV (raw_sample_recorder.py) are
                     two; SessionManager starts and ends them together
  SessionRepository  the saved sessions as the Sessions screen reads them
                     (SqliteSessionRepository)
"""
from __future__ import annotations      # `list` is a method name below: annotations stay unevaluated

from typing import Protocol

from backend.sessions.model import LapRecord, SessionInfo, SessionSummary


class SessionRecorder(Protocol):
    def begin(self, info: SessionInfo) -> None: ...
    def end(self) -> None: ...


class SessionRepository(Protocol):
    def list(self, limit: int = 200) -> list[SessionSummary]:
        """Newest first."""

    def laps(self, session_id: int) -> list[LapRecord]:
        """In lap order."""
