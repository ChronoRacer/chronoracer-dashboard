"""Session value objects (what a session is, what the Sessions screen lists)."""
from dataclasses import dataclass
from typing import Optional

KINDS = ("drive", "race")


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

    @property
    def duration_s(self) -> Optional[float]:
        if self.ended_at is None:
            return None
        return max(0.0, self.ended_at - self.started_at)
