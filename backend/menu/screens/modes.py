"""
The mode screens: Jazda and Wyścig over the gauge dash, and the track pick
before a race.

In a mode the keys may do three things only (driver ruling 2026-10-07):
switch the layout (↑↓, layout keys, digits 1–8), acknowledge an alarm, flag
or message (OK/ESC while one is up), and ask to end the mode (ESC with
nothing to acknowledge, or +). No gauge editing, no settings, no tracks.
"""
from __future__ import annotations      # `list` is a method name below: annotations stay unevaluated
from typing import Callable, Optional, Protocol

from backend.app.ports import DashPort
from backend.modes.base import Mode, ModeResult
from backend.menu.screens import maps
from backend.menu import formatting
from backend.menu.widgets import Column, ConfirmDialog, ListScreen, Row
from backend.menu.screen import Screen
from backend.tracks.model import Track, TrackInfo

LAPS = ("okrążenie", "okrążenia", "okrążeń")


def summary_text(result: ModeResult) -> str:
    """The toast after a mode ends: "Zapisano wyścig · 23:41 · 12 okrążeń · najlepsze 1:42.31"."""
    if result.kind == "race":
        text = f"Zapisano wyścig · {formatting.duration(result.duration_s)} · {formatting.plural(result.laps, LAPS)}"
        if result.best_lap is not None:
            text += f" · najlepsze {formatting.lap_time(result.best_lap)}"
        return text
    return f"Zapisano jazdę · {formatting.duration(result.duration_s)}"


class ModeScreen(Screen):
    kind = "mode"

    def __init__(self, mode: Mode, dash: DashPort, car_name: str):
        super().__init__(mode.title)
        self.mode = mode
        self._dash = dash
        self._car = car_name

    def on_enter(self) -> None:
        self._dash.set_editable(False)
        self.mode.begin()

    def on_leave(self) -> None:
        self.mode.end()                       # idempotent: also covers an app shutdown

    def view(self) -> dict:
        track: Optional[Track] = getattr(self.mode, "track", None)
        return {"mode": self.mode.kind, "car": self._car,
                "startedAt": self.mode.started_at or 0.0,
                "track": {"name": track.name, "sectors": track.sector_count()} if track else None}

    def hint(self) -> str:
        return "↑↓ układ · 1–8 układ o numerze · ESC zakończ"

    def handle(self, action: str) -> bool:
        if action in ("Up", "Down") or action.startswith("config:"):
            self._dash.send(action)
        elif action in ("OK", "Cancel") and self._dash.ack_pending():
            self._dash.send(action)
        elif action in ("Cancel", "Menu"):
            self._ask_end()
        elif action == "OK":
            pass                              # nothing to acknowledge: OK does nothing in a mode
        else:
            return False
        return True

    def _ask_end(self) -> None:
        title = "Zakończyć wyścig?" if self.mode.kind == "race" else "Zakończyć jazdę?"
        self.nav.push(ConfirmDialog(title, "Sesja zostanie zapisana.", self._finish))

    def _finish(self) -> None:
        nav = self.nav
        self.mode.end()
        nav.pop_to_root()
        nav.toast(summary_text(self.mode.result()), "ok")


class TrackCatalog(Protocol):
    """The part of TrackRepository the race needs."""

    def list(self) -> list[TrackInfo]: ...
    def get(self, track_id: str) -> Optional[Track]: ...


class RaceTrackPickScreen(ListScreen):
    """Wyścig, the track pick: the car is the one chosen in Samochód (shown, not
    asked); the driver picks the track and the race starts."""

    def __init__(self, tracks: TrackCatalog, make_race: Callable[[Track], Screen], car_name: str):
        super().__init__("Wyścig")
        self._tracks = tracks
        self._make_race = make_race
        self._car = car_name
        self._maps: dict[str, dict] = {}

    def columns(self) -> list[Column]:
        return [Column("name", "Tor", 0.6), Column("length", "Długość", 0.2, "right"),
                Column("sectors", "Sektory", 0.2, "right")]

    def load_rows(self) -> list[Row]:
        return [Row({"name": t.name, "length": formatting.distance(t.length_m), "sectors": str(t.sector_count)},
                    key=t.id) for t in self._tracks.list()]

    def empty_text(self) -> str:
        return "Brak torów. Dodaj tor w zakładce Tory."

    def hint(self) -> str:
        return "↑↓ wybierz tor · OK start · ESC wróć"

    def detail(self, row: Row) -> dict:
        return {"title": row.cells["name"], "lines": [
            {"label": "Auto", "value": self._car},
            {"label": "Długość", "value": row.cells["length"]},
            {"label": "Sektory", "value": row.cells["sectors"]}]}

    def preview(self, row: Row) -> Optional[dict]:
        if row.key not in self._maps:
            track = self._tracks.get(row.key)
            self._maps[row.key] = maps.track_map(track) if track is not None else None
        return self._maps[row.key]

    def on_ok(self, row: Row) -> None:
        track = self._tracks.get(row.key)
        if track is None:
            self.nav.toast("Nie ma już tego toru", "error")
            self.refresh()
            return
        self.nav.replace(self._make_race(track))
