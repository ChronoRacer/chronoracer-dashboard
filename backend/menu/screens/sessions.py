"""
Sesje — the saved drives and races.

  SessionListScreen    newest first: when, what, where, how long, laps, best
                       lap, CSV files written; OK opens the session
  SessionScreen        one session's menu: its laps, adding or deleting its
                       CSV files, deleting the session for good
  SessionDetailScreen  one session's laps with their sector times

A session is deleted only here, by the driver, after a question that says it
can't be undone; its CSV files go first, then everything in the store.
"""
import os
from typing import Callable, Optional

from backend.cars.contracts import CarDirectory
from backend.sessions.contracts import SessionExporter, SessionRepository
from backend.sessions.model import SessionSummary, best_lap
from backend.menu import formatting
from backend.menu.screen import Screen
from backend.menu.widgets import Column, ConfirmDialog, InfoDialog, ListScreen, MenuItem, MenuScreen, Row
from backend.tracks.model import MAX_SECTORS

ONGOING = "trwa"                 # a session with no end yet
FILE_LABELS = {"laps": "Okrążenia", "values": "Dane z czujników"}

# Lap table widths (fractions of the table): a sector column is 0.16 wide, all
# of them together at most 0.55 (narrower with 4–5 sectors); the note column at
# the end takes what is left.
LAP_W, TIME_W, SECTOR_W, ALL_SECTORS_W = 0.1, 0.18, 0.16, 0.55


def kind_text(kind: str) -> str:
    return "Wyścig" if kind == "race" else "Jazda"


def _cells(s: SessionSummary, written: bool) -> dict:
    return {"date": formatting.date_time(s.started_at),
            "kind": kind_text(s.kind),
            "track": s.track_name or formatting.NONE,
            "time": ONGOING if s.ended_at is None else formatting.duration(s.duration_s),
            "laps": str(s.lap_count) if s.kind == "race" or s.lap_count else formatting.NONE,
            "best": formatting.lap_time(s.best_lap),
            "csv": "tak" if written else ""}


def session_title(s: SessionSummary) -> str:
    """"Wyścig · 07.10 14:05": the title of a session's menu."""
    return f"{kind_text(s.kind)} · {formatting.date_time(s.started_at)}"


class SessionListScreen(ListScreen):
    def __init__(self, repo: SessionRepository, cars: Optional[CarDirectory],
                 make_session: Callable[[SessionSummary], Screen], exporter: Optional[SessionExporter] = None):
        super().__init__("Sesje")
        self._repo = repo
        self._cars = cars
        self._make_session = make_session
        self._exporter = exporter
        self._sessions: dict[int, SessionSummary] = {}
        self._written: dict[int, list[str]] = {}       # session id → its CSV files on disk
        self._car_names: dict[str, str] = {}

    def columns(self) -> list[Column]:
        return [Column("date", "Data", 0.19), Column("kind", "Typ", 0.12), Column("track", "Tor", 0.24),
                Column("time", "Czas", 0.12, "right"), Column("laps", "Okr.", 0.08, "right"),
                Column("best", "Najlepsze", 0.15, "right"), Column("csv", "CSV", 0.1)]

    def load_rows(self) -> list[Row]:
        sessions = self._repo.list()
        self._sessions = {s.id: s for s in sessions}
        self._written = self._exporter.exported() if self._exporter is not None else {}
        self._car_names.clear()
        return [Row(_cells(s, s.id in self._written), s.id) for s in sessions]

    def empty_text(self) -> str:
        return "Brak zapisanych sesji"

    def detail(self, row: Row) -> Optional[dict]:
        s = self._sessions.get(row.key)
        if s is None:
            return None
        title = f"Wyścig · {s.track_name}" if s.kind == "race" and s.track_name else kind_text(s.kind)
        return {"title": title, "lines": [
            {"label": "Auto", "value": self._car_name(s.car)},
            {"label": "Początek", "value": formatting.date_time(s.started_at)},
            {"label": "Koniec", "value": ONGOING if s.ended_at is None else formatting.date_time(s.ended_at)},
            {"label": "Okrążenia", "value": str(s.lap_count) if s.lap_count else "brak"},
            {"label": "Dane z czujników", "value": "są" if s.has_values else "brak"},
            {"label": "Pliki CSV", "value": "zapisane" if s.id in self._written else "brak"}]}

    def _car_name(self, car_id: str) -> str:
        """The car's name from cars/<id>.json, read once per refresh (the panel
        is drawn several times a second); a car no longer there shows its id."""
        if not car_id:
            return formatting.NONE
        if car_id not in self._car_names:
            info = self._cars.get(car_id) if self._cars is not None else None
            self._car_names[car_id] = info.name if info is not None else car_id
        return self._car_names[car_id]

    def on_ok(self, row: Row) -> None:
        s = self._sessions.get(row.key)
        if s is not None:
            self.nav.push(self._make_session(s))


class SessionScreen(MenuScreen):
    """One session's menu. The items follow the session's state: "Okrążenia"
    greyed out without laps (a drive never has any), "Dodaj pliki CSV" or
    "Usuń pliki CSV" by whether its files are on disk, "Usuń sesję" greyed
    out while the session has no end. Rebuilt after every action, since a
    dialog closing over it does not bring it back on top."""

    def __init__(self, session: SessionSummary, repo: SessionRepository,
                 make_laps: Callable[[SessionSummary], Screen], exporter: Optional[SessionExporter] = None):
        super().__init__(session_title(session), [])
        self._s = session
        self._repo = repo
        self._make_laps = make_laps
        self._exporter = exporter
        self._rebuild()
        self.index = next((i for i, item in enumerate(self.items) if item.enabled), 0)

    def on_resume(self) -> None:
        self._rebuild()

    def _rebuild(self) -> None:
        s = self._s
        items = [MenuItem("Okrążenia", self._open_laps, str(s.lap_count) if s.lap_count else "brak",
                          bool(s.lap_count))]
        if self._exporter is not None:
            written = self._exporter.exported().get(s.id, [])
            if written:
                items.append(MenuItem("Usuń pliki CSV", self._ask_delete_files,
                                      ", ".join(os.path.basename(p) for p in written)))
            else:
                what = [text for text, has in (("okrążenia", s.lap_count), ("dane z czujników", s.has_values)) if has]
                items.append(MenuItem("Dodaj pliki CSV", self._add_files,
                                      ", ".join(what) or "brak danych do zapisania", bool(what)))
        ended = s.ended_at is not None
        items.append(MenuItem("Usuń sesję", self._ask_delete_session,
                              "na stałe, z plikami CSV" if ended else "sesja trwa", ended))
        self.items = items
        self.index = min(self.index, len(items) - 1)

    def _open_laps(self) -> None:
        self.nav.push(self._make_laps(self._s))

    def _add_files(self) -> None:
        nav = self.nav
        try:
            files = self._exporter.export(self._s.id)
        except OSError as e:
            self._rebuild()
            nav.push(InfoDialog("Nie zapisano plików", e.strerror or str(e), "error"))
            return
        self._rebuild()
        if not files:
            nav.push(InfoDialog("Brak danych do zapisania", "Ta sesja nie ma okrążeń ani danych z czujników."))
            return
        lines = [f"{FILE_LABELS.get(what, what)}: {_folder_and_name(path)}" for what, path in files.items()]
        nav.push(InfoDialog("Zapisano pliki CSV", "\n".join(lines)))

    def _ask_delete_files(self) -> None:
        names = ", ".join(os.path.basename(p) for p in self._exporter.exported().get(self._s.id, []))
        self.nav.push(ConfirmDialog("Usunąć pliki CSV?",
                                    f"{names}\nSesja zostaje w aucie, pliki można dodać od nowa.",
                                    self._delete_files))

    def _delete_files(self) -> None:
        nav = self.nav
        try:
            self._exporter.delete(self._s.id)
        except OSError as e:
            self._rebuild()
            nav.push(InfoDialog("Nie usunięto plików", e.strerror or str(e), "error"))
            return
        self._rebuild()
        nav.toast("Usunięto pliki CSV", "ok")

    def _ask_delete_session(self) -> None:
        self.nav.push(ConfirmDialog(
            "Usunąć sesję na stałe?",
            f"{self.title}: okrążenia, dane z czujników i pliki CSV znikną z auta. Tego nie da się cofnąć.",
            self._delete_session))

    def _delete_session(self) -> None:
        """Files first: when they can't be deleted the session stays whole.
        Back to the list after, which reads the sessions again."""
        nav = self.nav
        try:
            if self._exporter is not None:
                self._exporter.delete(self._s.id)
            self._repo.delete(self._s.id)
        except OSError as e:
            self._rebuild()
            nav.push(InfoDialog("Nie usunięto sesji", e.strerror or str(e), "error"))
            return
        nav.pop()
        nav.toast("Usunięto sesję", "ok")


def _folder_and_name(path: str) -> str:
    """"obd_logs/drive_3_laps.csv" out of the full path: enough to find the file."""
    folder, name = os.path.split(path)
    return f"{os.path.basename(folder)}/{name}" if os.path.basename(folder) else name


class SessionDetailScreen(ListScreen):
    """One session's laps. As many sector columns as the session's laps have
    sectors (≤ 5); the best lap — the shortest one whose line crossings are
    beyond doubt, a missed sector gate or not — is marked, and an
    invalid lap is dimmed."""

    def __init__(self, repo: SessionRepository, session: SessionSummary):
        super().__init__("Okrążenia")                # under the session's menu, which names the session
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
        best = best_lap(laps)
        rows = []
        for i, lap in enumerate(laps):
            sectors = [lap.sectors[k] if k < len(lap.sectors) else None for k in range(n)]
            notes = [text for text, on in (("najlepsze", lap is best),
                                           ("niepewny pomiar", not lap.certain),
                                           ("bez sektorów", None in sectors)) if on]
            cells = {"lap": str(lap.lap_number), "time": formatting.lap_time(lap.lap_time), "valid": " · ".join(notes)}
            cells.update({f"s{k}": formatting.lap_time(v) for k, v in enumerate(sectors, 1)})
            rows.append(Row(cells, i, "best" if lap is best else ("dim" if not lap.valid else "")))
        return rows

    def empty_text(self) -> str:
        return "Brak okrążeń w tej sesji"

    def hint(self) -> str:
        return "↑↓ przewiń · ESC wróć"
