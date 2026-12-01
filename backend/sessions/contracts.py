"""
The sessions package's contracts, kept apart from the implementations (the
SQLite record, the CSV, the read side) so the modes and screens never have
to import them.

  SessionRecorder    anything that keeps the data of a session — the
                     full-rate SQLite record (backend/recording/drive_store.py)
                     and the per-session raw CSV (raw_sample_recorder.py) are
                     two; SessionManager starts and ends them together
  SessionRepository  the saved sessions as the Sessions screen reads them,
                     and deleting one (SqliteSessionRepository)
  TrackSessions      the sessions raced on a track, as the track screens
                     need them (SqliteSessionRepository too)
  SessionExporter    writes a saved session to files someone can take off
                     the car, and deletes them again
                     (backend/recording/export.py CsvSessionExporter)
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

    def delete(self, session_id: int) -> bool:
        """Delete the session and everything recorded with it; False when
        there is no such session. OSError when it can't be deleted."""


class SessionExporter(Protocol):
    def export(self, session_id: int) -> dict[str, str]:
        """Write the session's files and return the path of each by what it
        holds: "laps" when the session has any, "values" when its sensor
        values were recorded; {} and no file when it has neither. OSError
        when a file can't be written."""

    def exported(self) -> dict[int, list[str]]:
        """The files already written, by session (a session without any is
        not in it)."""

    def delete(self, session_id: int) -> list[str]:
        """Delete the session's files and return their paths; the session
        itself stays. OSError when a file can't be deleted."""


class TrackSessions(Protocol):
    """A session points to its track by the track's id and keeps its name."""

    def count_on_track(self, track_id: str) -> int:
        """How many sessions were raced on this track."""

    def track_ids(self) -> set[str]:
        """Every track id a session points to, the deleted tracks' too: a
        new track must not take one of them."""

    def rename_track(self, track_id: str, name: str) -> int:
        """Give the track's sessions its new name; how many there were.
        OSError when they can't be changed."""
