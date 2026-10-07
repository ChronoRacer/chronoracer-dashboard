"""
Mode — the common life cycle of a drive and a race: begin() opens the
session, end() closes it; both are idempotent, so leaving the screen, the
driver's "end" and an app shutdown can all call end() safely.
"""
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Callable, Optional, Protocol

from backend.sessions.model import SessionInfo


class Sessions(Protocol):
    """The part of SessionManager a mode needs."""

    def begin(self, info: SessionInfo) -> None: ...
    def end(self) -> Optional[SessionInfo]: ...


@dataclass(frozen=True)
class ModeResult:
    kind: str
    duration_s: float
    laps: int = 0
    best_lap: Optional[float] = None


class Mode(ABC):
    kind: str = ""

    def __init__(self, sessions: Sessions, car_id: str, clock: Callable[[], float] = time.time):
        self._sessions = sessions
        self.car_id = car_id
        self._clock = clock
        self.started_at: Optional[float] = None
        self.ended_at: Optional[float] = None

    @property
    @abstractmethod
    def title(self) -> str: ...

    @abstractmethod
    def session_info(self) -> SessionInfo: ...

    @property
    def running(self) -> bool:
        return self.started_at is not None and self.ended_at is None

    def begin(self) -> None:
        if self.started_at is not None:
            return
        self.started_at = self._clock()
        self._sessions.begin(self.session_info())
        self._start()

    def end(self) -> None:
        if not self.running:
            return
        try:
            self._stop()
        finally:
            self._sessions.end()
            self.ended_at = self._clock()

    def result(self) -> ModeResult:
        if self.started_at is None:
            return ModeResult(self.kind, 0.0)
        end = self.ended_at if self.ended_at is not None else self._clock()
        return ModeResult(self.kind, max(0.0, end - self.started_at), *self._laps())

    def _start(self) -> None:
        """Extra start-up after the session opened (race: arm the timer)."""

    def _stop(self) -> None:
        """Extra shut-down before the session closes."""

    def _laps(self) -> tuple[int, Optional[float]]:
        return 0, None
