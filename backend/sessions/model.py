"""Session value objects (what a session is, what the Sessions screen lists)."""
from dataclasses import dataclass
from typing import Iterable, Optional


@dataclass(frozen=True)
class SessionInfo:
    kind: str                          # "drive" | "race"
    car: str                           # car profile id (cars/<car>.json)
    track_id: Optional[str] = None
    track_name: Optional[str] = None


@dataclass(frozen=True)
class LapRecord:
    lap_number: int
    lap_time: float
    sectors: tuple[Optional[float], ...]
    valid: bool
    ended_at: float                    # wall clock (same base as the drive's samples)
    certain: bool = True               # False: a line crossing is in doubt — never the best lap


@dataclass(frozen=True)
class SessionSummary:
    id: int
    kind: str
    car: str
    track_name: Optional[str]
    started_at: float
    ended_at: Optional[float]
    lap_count: int
    best_lap: Optional[float]
    has_values: bool = False           # sensor values were recorded with it (DRIVE_STORE_ENABLED)

    @property
    def duration_s(self) -> Optional[float]:
        if self.ended_at is None:
            return None
        return max(0.0, self.ended_at - self.started_at)


def best_lap(laps: Iterable[LapRecord]) -> Optional[LapRecord]:
    """The session's best lap: the shortest one whose start/finish crossings
    are beyond doubt (`certain`). A missed sector gate doesn't disqualify a
    lap; an uncertain one never counts — the lap timer's own rule, so the
    race strip and Sesje always name the same lap. The session list gets the
    same answer from SQL (SqliteSessionRepository.list)."""
    return min((lap for lap in laps if lap.certain), key=lambda lap: lap.lap_time, default=None)
