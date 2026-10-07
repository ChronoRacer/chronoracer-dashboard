"""
HomeScreen — the main menu the app starts on: six tiles (Jazda, Wyścig,
Tory, Samochód, Sesje, Ustawienia) and the car/GPS/OBD status. It is the
bottom of the screen stack and never leaves; ESC and + do nothing here.
"""
from typing import Callable

from backend.app.ports import StatusProvider
from backend.shell.screen import Screen

TILES = (
    ("drive", "Jazda", "Zegary i mapa, zapis jazdy"),
    ("race", "Wyścig", "Wybór toru, okrążenia i sektory"),
    ("tracks", "Tory", "Lista, nagrywanie, pendrive"),
    ("car", "Samochód", ""),
    ("sessions", "Sesje", "Zapisane jazdy i wyścigi"),
    ("settings", "Ustawienia", "Profil, układy zegarów, progi"),
)


class HomeScreen(Screen):
    kind = "home"
    live = True                          # GPS / car status change by themselves

    def __init__(self, make_screen: Callable[[str], Screen], status: StatusProvider):
        super().__init__("Menu")
        self._make = make_screen
        self._status = status
        self.index = 0

    def view(self) -> dict:
        status = self._status.status()
        items = [{"id": tid, "label": label, "detail": status.get("car", "") if tid == "car" else detail,
                  "enabled": True} for tid, label, detail in TILES]
        return {"items": items, "index": self.index, "status": status}

    def hint(self) -> str:
        return "←→ wybierz · OK otwórz"

    def handle(self, action: str) -> bool:
        if action in ("Left", "Up"):
            self.index = (self.index - 1) % len(TILES)
        elif action in ("Right", "Down"):
            self.index = (self.index + 1) % len(TILES)
        elif action == "OK":
            self.nav.push(self._make(TILES[self.index][0]))
        else:
            return False
        return True

    def tick(self, now: float) -> None:
        """Nothing to do — the navigator re-reads view() (and so the status)
        after every tick and redraws only when it changed."""
