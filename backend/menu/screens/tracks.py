"""
Tory — the tracks kept in the car, configuration only (nothing here times a
lap or records a session).

  TrackListScreen    the list (+ record a new one)
  TrackDetailScreen  one track: map, facts, rename / place the lines again / delete

A session keeps its track's id and name (backend/sessions/). Renaming a track
renames it in its sessions too; a track with sessions keeps its lines, since
their sector times were measured with them; deleting one says its sessions
stay, with its name.
"""
import logging
from typing import Callable, Optional

from backend.menu.screens import maps
from backend.menu import formatting
from backend.menu.screen import Screen
from backend.menu.widgets import Column, ConfirmDialog, ListScreen, Row, TextEntryScreen, cycle
from backend.sessions.contracts import TrackSessions
from backend.tracks.contracts import TrackRepository
from backend.tracks.model import MAX_NAME_LEN, Track, TrackError

log = logging.getLogger(__name__)

SOURCE_TEXT = {"recorded": "nagrany", "imported": "wgrany", "migrated": "ze starej wersji"}
RECORD = "__record__"
RECORD_STEPS = ("1. start nagrywania", "2. przejedź jedno okrążenie", "3. ustaw start/metę i sektory",
                "4. nadaj nazwę")


SESSIONS = ("sesja", "sesje", "sesji")


def track_facts(track: Track, sessions: int) -> list[dict]:
    return [{"label": "Długość", "value": formatting.distance(track.length_m)},
            {"label": "Sektory", "value": str(track.sector_count())},
            {"label": "Źródło", "value": SOURCE_TEXT.get(track.source, track.source)},
            {"label": "Utworzony", "value": formatting.date_time(track.created_at)},
            {"label": "Sesje", "value": str(sessions) if sessions else "brak"}]


def sessions_on(sessions: Optional[TrackSessions], track_id: str) -> int:
    return sessions.count_on_track(track_id) if sessions is not None else 0


class TrackListScreen(ListScreen):
    def __init__(self, repo: TrackRepository, make_record: Callable[[], Screen],
                 make_detail: Callable[[str], Screen], sessions: Optional[TrackSessions] = None):
        super().__init__("Tory")
        self._repo = repo
        self._sessions = sessions
        self._make_record = make_record
        self._make_detail = make_detail
        self._maps: dict[str, Optional[dict]] = {}
        self._details: dict[str, Optional[dict]] = {}

    def columns(self) -> list[Column]:
        return [Column("name", "Nazwa", 0.46), Column("length", "Długość", 0.18, "right"),
                Column("sectors", "Sektory", 0.14, "right"), Column("source", "Źródło", 0.22)]

    def load_rows(self) -> list[Row]:
        self._maps.clear()
        self._details.clear()
        blank = {"length": "", "sectors": "", "source": ""}
        rows = [Row({"name": "+ Nagraj nowy tor", **blank}, RECORD, "action")]
        rows += [Row({"name": t.name, "length": formatting.distance(t.length_m), "sectors": str(t.sector_count),
                      "source": SOURCE_TEXT.get(t.source, t.source)}, t.id) for t in self._repo.list()]
        return rows

    def on_resume(self) -> None:
        """Back from recording: the track that appeared meanwhile gets the
        cursor."""
        before = {row.key for row in self.rows}
        self.refresh()
        new = [row.key for row in self.rows if row.key not in before]
        if len(new) == 1:
            self.select_key(new[0])

    def detail(self, row: Row) -> Optional[dict]:
        if row.key == RECORD:
            return {"title": "Nagraj nowy tor", "lines": [{"label": step, "value": ""} for step in RECORD_STEPS]}
        if row.key not in self._details:                 # a full decode per render is too much
            track = self._repo.get(row.key)
            self._details[row.key] = ({"title": track.name,
                                       "lines": track_facts(track, sessions_on(self._sessions, row.key))}
                                      if track else None)
        return self._details[row.key]

    def preview(self, row: Row) -> Optional[dict]:
        if row.key == RECORD:
            return None
        if row.key not in self._maps:
            track = self._repo.get(row.key)
            self._maps[row.key] = maps.track_map(track) if track else None
        return self._maps[row.key]

    def on_ok(self, row: Row) -> None:
        if row.key == RECORD:
            self.nav.push(self._make_record())
        else:
            self.nav.push(self._make_detail(row.key))


class TrackDetailScreen(Screen):
    kind = "track_detail"

    def __init__(self, repo: TrackRepository, track_id: str, make_regate: Callable[[Track], Screen],
                 sessions: Optional[TrackSessions] = None):
        super().__init__("")
        self._repo = repo
        self._id = track_id
        self._make_regate = make_regate
        self._sessions = sessions
        self.track: Optional[Track] = None
        self.index = 0
        self._map: Optional[dict] = None
        self._session_count = 0

    def _load(self) -> None:
        self.track = self._repo.get(self._id)
        if self.track is None:
            nav = self.nav
            nav.pop()
            nav.toast("Nie ma już tego toru", "error")
            return
        self.title = self.track.name
        self._map = maps.track_map(self.track)
        self._session_count = sessions_on(self._sessions, self._id)     # sessions may be deleted meanwhile

    def on_enter(self) -> None:
        self._load()

    def on_resume(self) -> None:
        self._load()

    def _actions(self) -> list[tuple[str, bool]]:
        has_line = bool(self.track and self.track.centerline)
        return [("Zmień nazwę", True), ("Ustaw linie od nowa", has_line and not self._session_count),
                ("Usuń tor", True)]

    def view(self) -> dict:
        if self.track is None:
            return {"map": None, "info": [], "actions": [], "index": -1}
        return {"map": self._map, "info": track_facts(self.track, self._session_count),
                "actions": [{"label": label, "enabled": ok} for label, ok in self._actions()],
                "index": self.index}

    def hint(self) -> str:
        return "↑↓ wybierz · OK wykonaj · ESC wróć"

    def handle(self, action: str) -> bool:
        if action in ("Up", "Down"):
            self.index = cycle(self.index, len(self._actions()), action)
        elif action == "OK" and self.track is not None:
            label, enabled = self._actions()[self.index]
            if enabled:
                (self._rename, self._regate, self._ask_delete)[self.index]()
        elif action == "Cancel":
            self.nav.pop()
        else:
            return False
        return True

    def _rename(self) -> None:
        """The track first (it refuses a bad or taken name), then its sessions;
        when they can't be changed the track keeps its new name and the toast
        says so."""
        sessions_failed = []

        def apply(name: str) -> Optional[str]:
            try:
                stored = self._repo.rename(self._id, name)
            except TrackError as e:
                return str(e)
            if self._sessions is not None:
                try:
                    self._sessions.rename_track(self._id, stored.name)
                except OSError as e:
                    log.warning(f"[tracks] sessions of {self._id} not renamed: {e}")
                    sessions_failed.append(e)
            return None

        def after(name: str) -> None:
            if sessions_failed:
                nav.toast("Zmieniono nazwę toru, ale nie w jego sesjach", "error")
            else:
                nav.toast(f"Zmieniono nazwę: {name}", "ok")

        nav = self.nav
        self.nav.push(TextEntryScreen("Zmień nazwę", "Nowa nazwa toru", apply, initial=self.track.name,
                                      max_length=MAX_NAME_LEN, after=after))

    def _regate(self) -> None:
        self.nav.push(self._make_regate(self.track))

    def _ask_delete(self) -> None:
        name = self.track.name

        def delete() -> None:
            nav = self.nav
            self._repo.delete(self._id)
            nav.pop()
            nav.toast(f"Usunięto tor: {name}", "ok")

        n = self._session_count
        if n:
            counted = formatting.plural(n, SESSIONS)
            are = "są" if counted.endswith(SESSIONS[1]) else "jest"       # 2–4 sesje, but 1 sesja, 5 sesji
            stay = "Zostanie" if n == 1 else "Zostaną"
            title = "Na pewno usunąć tor?"
            message = (f"Na torze „{name}” {are} {counted}. {stay} w Sesjach z jego nazwą, "
                       "ale toru nie będzie już można wybrać do wyścigu.")
        else:
            title, message = "Usunąć tor?", f"„{name}” zostanie usunięty z auta."
        self.nav.push(ConfirmDialog(title, message, delete))
