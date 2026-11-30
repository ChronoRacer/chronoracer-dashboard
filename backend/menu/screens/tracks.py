"""
Tory — the tracks kept in the car, configuration only (nothing here times a
lap or records a session).

  TrackListScreen    the list (+ record a new one, + import from a source)
  TrackDetailScreen  one track: map, facts, rename / place the lines again / delete
  TrackImportScreen  tracks offered by a TrackSource (the pendrive today)
"""
import os
from dataclasses import replace
from typing import Callable, Optional, Sequence

from backend.menu.screens import maps
from backend.menu import formatting
from backend.menu.screen import Screen
from backend.menu.widgets import Column, ConfirmDialog, InfoDialog, ListScreen, Row, TextEntryScreen, cycle
from backend.tracks.contracts import TrackRepository, TrackSource
from backend.tracks.model import MAX_NAME_LEN, Track, TrackError

SOURCE_TEXT = {"recorded": "nagrany", "imported": "wgrany", "migrated": "ze starej wersji"}
RECORD = "__record__"
RECORD_STEPS = ("1. start nagrywania", "2. przejedź jedno okrążenie", "3. ustaw start/metę i sektory",
                "4. nadaj nazwę")


def track_facts(track: Track) -> list[dict]:
    return [{"label": "Długość", "value": formatting.distance(track.length_m)},
            {"label": "Sektory", "value": str(track.sector_count())},
            {"label": "Źródło", "value": SOURCE_TEXT.get(track.source, track.source)},
            {"label": "Utworzony", "value": formatting.date_time(track.created_at)}]


class TrackListScreen(ListScreen):
    def __init__(self, repo: TrackRepository, sources: Sequence[TrackSource],
                 make_record: Callable[[], Screen], make_import: Callable[[TrackSource], Screen],
                 make_detail: Callable[[str], Screen]):
        super().__init__("Tory")
        self._repo = repo
        self._sources = list(sources)
        self._make_record = make_record
        self._make_import = make_import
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
        rows += [Row({"name": f"+ Wgraj ({s.label.lower()})", **blank}, ("import", i), "action")
                 for i, s in enumerate(self._sources)]
        rows += [Row({"name": t.name, "length": formatting.distance(t.length_m), "sectors": str(t.sector_count),
                      "source": SOURCE_TEXT.get(t.source, t.source)}, t.id) for t in self._repo.list()]
        return rows

    def on_resume(self) -> None:
        """Back from recording or importing: the track that appeared meanwhile
        gets the cursor."""
        before = {row.key for row in self.rows}
        self.refresh()
        new = [row.key for row in self.rows if isinstance(row.key, str) and row.key not in before]
        if len(new) == 1:
            self.select_key(new[0])

    def detail(self, row: Row) -> Optional[dict]:
        if row.key == RECORD:
            return {"title": "Nagraj nowy tor", "lines": [{"label": step, "value": ""} for step in RECORD_STEPS]}
        if isinstance(row.key, tuple):
            source = self._sources[row.key[1]]
            return {"title": f"Wgraj tor: {source.label.lower()}",
                    "lines": [{"label": label, "value": value} for label, value in source.describe()]}
        if row.key not in self._details:                 # a full decode per render is too much
            track = self._repo.get(row.key)
            self._details[row.key] = {"title": track.name, "lines": track_facts(track)} if track else None
        return self._details[row.key]

    def preview(self, row: Row) -> Optional[dict]:
        if not isinstance(row.key, str) or row.key == RECORD:
            return None
        if row.key not in self._maps:
            track = self._repo.get(row.key)
            self._maps[row.key] = maps.track_map(track) if track else None
        return self._maps[row.key]

    def on_ok(self, row: Row) -> None:
        if row.key == RECORD:
            self.nav.push(self._make_record())
        elif isinstance(row.key, tuple):
            self.nav.push(self._make_import(self._sources[row.key[1]]))
        else:
            self.nav.push(self._make_detail(row.key))


class TrackDetailScreen(Screen):
    kind = "track_detail"

    def __init__(self, repo: TrackRepository, track_id: str, make_regate: Callable[[Track], Screen]):
        super().__init__("")
        self._repo = repo
        self._id = track_id
        self._make_regate = make_regate
        self.track: Optional[Track] = None
        self.index = 0
        self._map: Optional[dict] = None

    def _load(self) -> None:
        self.track = self._repo.get(self._id)
        if self.track is None:
            nav = self.nav
            nav.pop()
            nav.toast("Nie ma już tego toru", "error")
            return
        self.title = self.track.name
        self._map = maps.track_map(self.track)

    def on_enter(self) -> None:
        self._load()

    def on_resume(self) -> None:
        self._load()

    def _actions(self) -> list[tuple[str, bool]]:
        has_line = bool(self.track and self.track.centerline)
        return [("Zmień nazwę", True), ("Ustaw linie od nowa", has_line), ("Usuń tor", True)]

    def view(self) -> dict:
        if self.track is None:
            return {"map": None, "info": [], "actions": [], "index": -1}
        return {"map": self._map, "info": track_facts(self.track),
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
        def apply(name: str) -> Optional[str]:
            try:
                self._repo.rename(self._id, name)
            except TrackError as e:
                return str(e)
            return None

        nav = self.nav
        self.nav.push(TextEntryScreen("Zmień nazwę", "Nowa nazwa toru", apply, initial=self.track.name,
                                      max_length=MAX_NAME_LEN,
                                      after=lambda name: nav.toast(f"Zmieniono nazwę: {name}", "ok")))

    def _regate(self) -> None:
        self.nav.push(self._make_regate(self.track))

    def _ask_delete(self) -> None:
        name = self.track.name

        def delete() -> None:
            nav = self.nav
            self._repo.delete(self._id)
            nav.pop()
            nav.toast(f"Usunięto tor: {name}", "ok")

        self.nav.push(ConfirmDialog("Usunąć tor?", f"„{name}” zostanie usunięty z auta.", delete))


class TrackImportScreen(ListScreen):
    """Tracks a source offers; OK copies one into the car (a name already in
    use gets " 2", " 3"… — nothing is overwritten). Rescans every 2 s while
    the list is empty, so a pendrive plugged in later shows up by itself."""

    RESCAN_S = 2.0
    live = True                              # a pendrive plugged in later shows up by itself

    def __init__(self, source: TrackSource, repo: TrackRepository):
        super().__init__(f"Wgraj tor: {source.label.lower()}")
        self._source = source
        self._repo = repo
        self._status = ""
        self._last_scan = float("-inf")
        self._maps: dict[str, Optional[dict]] = {}

    def columns(self) -> list[Column]:
        return [Column("name", "Tor", 0.6), Column("length", "Długość", 0.2, "right"),
                Column("sectors", "Sektory", 0.2, "right")]

    def load_rows(self) -> list[Row]:
        infos = self._source.available()
        self._status = self._source.status()
        self._maps.clear()
        return [Row({"name": t.name, "length": formatting.distance(t.length_m), "sectors": str(t.sector_count)},
                    t.id) for t in infos]

    def tick(self, now: float) -> None:
        if not self.rows and now - self._last_scan >= self.RESCAN_S:
            self._last_scan = now
            self.refresh()

    def empty_text(self) -> str:
        return self._status or "Brak torów do wgrania"

    def hint(self) -> str:
        return "↑↓ wybierz · OK wgraj · ESC wróć"

    def detail(self, row: Row) -> dict:
        lines = [{"label": "plik", "value": os.path.basename(str(row.key))},
                 {"label": "Długość", "value": row.cells["length"]},
                 {"label": "Sektory", "value": row.cells["sectors"]}]
        if self._status:
            lines.append({"label": "uwaga", "value": self._status})
        return {"title": row.cells["name"], "lines": lines}

    def preview(self, row: Row) -> Optional[dict]:
        if row.key not in self._maps:
            try:
                self._maps[row.key] = maps.track_map(self._source.load(row.key))
            except TrackError:
                self._maps[row.key] = None
        return self._maps[row.key]

    def on_ok(self, row: Row) -> None:
        try:
            track = self._source.load(row.key)
        except TrackError as e:
            self.nav.push(InfoDialog("Nie można wgrać toru", str(e), "error"))
            self.refresh()
            return
        name = self._repo.unique_name(track.name)
        stored = self._repo.save(replace(track, id=self._repo.unique_id(track.id), name=name,
                                         source="imported"))
        nav = self.nav
        nav.pop()
        renamed = " (nazwa była zajęta)" if stored.name != track.name else ""
        nav.toast(f"Zaimportowano: {stored.name}{renamed}", "ok")
