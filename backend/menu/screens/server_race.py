"""
Serwer wyścigu — the driver starts the race on Chronoracer from the car and
sees how far the server has got.

Two lines. "Uruchom wyścig" asks first, showing the ids it will send (race
id from the clock, driver id from the active profile), then hands the start
to the port. "Stan na serwerze" says what Relay last answered; OK on it asks
again. Requests run in the background (backend/relay/server_race.py), so the
page only reads the state: on every tick it tells the driver what came of a
start it sent, and while the server is still getting ready it asks for the
status again every POLL_S.
"""
from typing import Optional

from backend.app.ports import ServerRacePort, ServerRaceState
from backend.menu.widgets import ConfirmDialog, InfoDialog, MenuItem, MenuScreen
from backend.menu.screens.settings import SettingsEntry

POLL_S = 10.0

FAILED = "failed"
PHASES = {
    "starting": "startuje (kilka minut)",
    FAILED: "start się nie udał",
    "stopping": "zatrzymywanie",
    "exporting": "eksport danych",
    "destroying": "usuwanie serwera",
}
READY = "gotowy, auto może wysyłać dane"
NOT_READY = "postawiony, czeka na Core"


def status_text(s: ServerRaceState) -> str:
    """The server's state in one line, as the driver reads it."""
    if not s.known:
        return s.error or "sprawdzam…"
    if not s.race_id:
        text = "brak aktywnego wyścigu"
    elif s.phase == "applied":
        text = f"{s.race_id} · {READY if s.ready else NOT_READY}"
    else:
        text = f"{s.race_id} · {PHASES.get(s.phase, s.phase)}"
        if s.phase == FAILED and s.detail:
            text += f": {s.detail}"
    return f"{text} · {s.error}" if s.error else text


def can_start(s: ServerRaceState) -> bool:
    """Relay takes a start when no race is active, or to retry a failed one."""
    return s.known and not s.busy and (not s.race_id or s.phase == FAILED)


def waiting(s: ServerRaceState) -> bool:
    """The server is on its way somewhere: worth asking again."""
    return bool(s.race_id) and s.phase != FAILED and not s.ready


def server_race_entry(race: Optional[ServerRacePort]) -> SettingsEntry:
    """The line in Ustawienia. Beside it: what the server was doing when the
    page was last open (nothing is asked from the settings menu itself).
    Greyed out when the car has no way to log in to Relay."""
    if race is None:
        return SettingsEntry("Serwer wyścigu", lambda: "", None)

    def detail() -> str:
        s = race.state()
        return status_text(s) if s.known else ""
    return SettingsEntry("Serwer wyścigu", detail, lambda: ServerRaceScreen(race))


class ServerRaceScreen(MenuScreen):
    live = True                          # the state changes while the page is open

    def __init__(self, race: ServerRacePort):
        self._race = race
        self._sent: Optional[str] = None             # the race id of a start not yet answered for
        self._next_poll: Optional[float] = None
        super().__init__("Serwer wyścigu", [])
        self.items = self._items()

    def on_enter(self) -> None:
        self._race.refresh()

    def hint(self) -> str:
        return "↑↓ wybierz · OK wykonaj · ESC wróć"

    def view(self) -> dict:
        self.items = self._items()
        return super().view()

    def handle(self, action: str) -> bool:
        self.items = self._items()                   # the line under the cursor as it is now
        return super().handle(action)

    def tick(self, now: float) -> None:
        s = self._race.state()
        if self._sent is not None and s.busy != "start":
            race_id, self._sent = self._sent, None
            if s.start_error:
                self.nav.push(InfoDialog("Nie uruchomiono wyścigu", s.start_error, "error"))
            else:
                self.nav.toast(f"Wyścig {race_id} startuje", "ok")
        if s.busy or self._next_poll is None:
            self._next_poll = now + POLL_S           # counted from the last request, or the first tick
        elif waiting(s) and now >= self._next_poll:
            self._next_poll = now + POLL_S
            self._race.refresh()

    # ── the two lines ────────────────────────────────────────────────────────
    def _items(self) -> list[MenuItem]:
        s = self._race.state()
        label = "Ponów uruchomienie" if s.phase == FAILED else "Uruchom wyścig"
        if can_start(s):
            race_id, driver_id = self._race.plan()
            start = MenuItem(label, self._ask, f"ID {race_id} · kierowca {driver_id}")
        elif s.busy == "start":
            start = MenuItem(label, self._ask, "wysyłam…", False)
        elif s.known and s.race_id:
            start = MenuItem(label, self._ask, "wyścig już jest na serwerze", False)
        else:
            start = MenuItem(label, self._ask, "", False)
        return [start, MenuItem("Stan na serwerze", self._race.refresh, status_text(s))]

    def _ask(self) -> None:
        race_id, driver_id = self._race.plan()       # once: what the dialog shows is what is sent

        def send() -> None:
            self._sent = race_id
            self._race.start(race_id, driver_id)

        self.nav.push(ConfirmDialog(
            "Uruchomić wyścig na serwerze?",
            f"ID {race_id}, kierowca {driver_id}. Stawianie serwera trwa kilka minut.", send))
