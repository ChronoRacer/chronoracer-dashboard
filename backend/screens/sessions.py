"""
Sesje — the saved drives and races, read only.

  SessionListScreen    newest first: when, what, where, how long, laps, best lap
  SessionDetailScreen  one session's laps with their sector times

Nothing here deletes a session: race data is never deleted from the car.
"""
from typing import Callable, Optional, Protocol

from backend.cars.catalog import CarInfo
from backend.sessions.contracts import SessionRepository
from backend.sessions.model import SessionSummary
from backend.shell import fmt
from backend.shell.screen import Screen
from backend.shell.widgets import Column, ListScreen, Row
from backend.tracks.model import MAX_SECTORS

ONGOING = "trwa"                 # a session with no end yet

# Lap table widths (fractions of the table): a sector column is 0.16 wide, all
# of them together at most 0.55 (narrower with 4–5 sectors); the note column at
# the end takes what is left.
LAP_W, TIME_W, SECTOR_W, ALL_SECTORS_W = 0.1, 0.18, 0.16, 0.55


class CarNames(Protocol):
    """The part of CarCatalog the sessions need: a car's name by its id."""

    def get(self, car_id: str) -> Optional[CarInfo]: ...


def kind_text(kind: str) -> str:
    return "Wyścig" if kind == "race" else "Jazda"


def _cells(s: SessionSummary) -> dict:
    return {"date": fmt.date_time(s.started_at),
            "kind": kind_text(s.kind),
            "track": s.track_name or fmt.NONE,
            "time": ONGOING if s.ended_at is None else fmt.duration(s.duration_s),
            "laps": str(s.lap_count) if s.kind == "race" or s.lap_count else fmt.NONE,
            "best": fmt.lap_time(s.best_lap)}


class SessionListScreen(ListScreen):
    def __init__(self, repo: SessionRepository, cars: Optional[CarNames],
                 make_detail: Callable[[SessionSummary], Screen]):
        super().__init__("Sesje")
        self._repo = repo
        self._cars = cars
        self._make_detail = make_detail
        self._sessions: dict[int, SessionSummary] = {}
        self._car_names: dict[str, str] = {}

    def columns(self) -> list[Column]:
        return [Column("date", "Data", 0.2), Column("kind", "Typ", 0.14), Column("track", "Tor", 0.26),
                Column("time", "Czas", 0.13, "right"), Column("laps", "Okr.", 0.1, "right"),
                Column("best", "Najlepsze", 0.17, "right")]

    def load_rows(self) -> list[Row]:
        sessions = self._repo.list()
        self._sessions = {s.id: s for s in sessions}
        self._car_names.clear()
        return [Row(_cells(s), s.id) for s in sessions]

    def empty_text(self) -> str:
        return "Brak zapisanych sesji"

    def detail(self, row: Row) -> Optional[dict]:
        s = self._sessions.get(row.key)
        if s is None:
            return None
        title = f"Wyścig · {s.track_name}" if s.kind == "race" and s.track_name else kind_text(s.kind)
        return {"title": title, "lines": [
            {"label": "Auto", "value": self._car_name(s.car)},
            {"label": "Początek", "value": fmt.date_time(s.started_at)},
            {"label": "Koniec", "value": ONGOING if s.ended_at is None else fmt.date_time(s.ended_at)}]}

    def _car_name(self, car_id: str) -> str:
        """The car's name from cars/<id>.json, read once per refresh (the panel
        is drawn several times a second); a car no longer there shows its id."""
        if not car_id:
            return fmt.NONE
        if car_id not in self._car_names:
            info = self._cars.get(car_id) if self._cars is not None else None
            self._car_names[car_id] = info.name if info is not None else car_id
        return self._car_names[car_id]

    def on_ok(self, row: Row) -> None:
        s = self._sessions.get(row.key)
        if s is not None:
            self.nav.push(self._make_detail(s))


class SessionDetailScreen(ListScreen):
    """One session's laps. As many sector columns as the session's laps have
    sectors (≤ 5); the best lap — the shortest one whose line crossings are
    beyond doubt, a missed sector gate or not (spec §2.3) — is marked, and an
    invalid lap is dimmed."""

    def __init__(self, repo: SessionRepository, session: SessionSummary):
        super().__init__(f"{kind_text(session.kind)} · {fmt.date_time(session.started_at)}")
        self._repo = repo
        self._session = session
        self._sectors = 0

    def columns(self) -> list[Column]:
        n = self._sectors
        width = round(min(SECTOR_W, ALL_SECTORS_W / n), 3) if n else 0.0
        cols = [Column("lap", "Okr.", LAP_W, "right"), Column("time", "Czas", TIME_W, "right")]
        cols += [Column(f"s{i}", f"S{i}", width, "right") for i in range(1, n + 1)]
        return cols + [Column("valid", "", round(1.0 - LAP_W - TIME_W - n * width, 3))]

    def load_rows(self) -> list[Row]:
        laps = self._repo.laps(self._session.id)
        n = self._sectors = min(MAX_SECTORS, max((len(lap.sectors) for lap in laps), default=0))
        best = min((lap for lap in laps if lap.certain), key=lambda lap: lap.lap_time, default=None)
        rows = []
        for i, lap in enumerate(laps):
            sectors = [lap.sectors[k] if k < len(lap.sectors) else None for k in range(n)]
            notes = [text for text, on in (("najlepsze", lap is best),
                                           ("niepewny pomiar", not lap.certain),
                                           ("bez sektorów", None in sectors)) if on]
            cells = {"lap": str(lap.lap_number), "time": fmt.lap_time(lap.lap_time), "valid": " · ".join(notes)}
            cells.update({f"s{k}": fmt.lap_time(v) for k, v in enumerate(sectors, 1)})
            rows.append(Row(cells, i, "best" if lap is best else ("dim" if not lap.valid else "")))
        return rows

    def empty_text(self) -> str:
        return "Brak okrążeń w tej sesji"

    def hint(self) -> str:
        return "↑↓ przewiń · ESC wróć"
