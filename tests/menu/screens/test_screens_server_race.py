"""
Serwer wyścigu — the page where the driver starts the race on Chronoracer.
Driven through the Navigator like the car's keys do; behind it the real
ServerRace and Relay client, with a scripted `http` instead of the network.
The page only reads state on its tick, so the tests tick like the app does.
"""
import time

from backend.menu.navigator import Navigator
from backend.menu.widgets import MenuItem, MenuScreen
from backend.relay.server_race import ServerRace
from backend.menu.screens.factory import AppDeps, AppScreens
from backend.menu.screens.server_race import POLL_S, ServerRaceScreen
from tests.relay.fakes import FAILED, NO_RACE, READY, STARTED, STARTING, Http, make, token_answer
from tests.relay.test_server_race import Held, now_run


def at(hour: int, minute: int) -> float:
    return time.mktime((2026, 11, 24, hour, minute, 0, 0, 0, -1))


class App:
    """A menu with the page on top, as after Ustawienia › Serwer wyścigu."""

    def __init__(self, script, *, spawn=now_run, profile="Szymon"):
        self.wall = [at(14, 5)]                  # the car's clock: the race id comes from it
        self.mono = [100.0]                      # the navigator's clock: ticks and toasts
        self.http = Http({"/oauth/token": [token_answer()], **script})
        client, _ = make(self.http)
        self.race = ServerRace(client, active_profile=lambda: profile, clock=lambda: self.wall[0], spawn=spawn)
        self.nav = Navigator(MenuScreen("Ustawienia", [MenuItem("x", lambda: None)]), clock=lambda: self.mono[0])
        self.nav.push(ServerRaceScreen(self.race))

    def tick(self, seconds: float = 0.25):
        self.mono[0] += seconds
        self.nav.tick()

    def press(self, *actions):
        for a in actions:
            self.nav.handle(a)

    @property
    def page(self):
        return self.nav.snapshot()["base"]

    @property
    def overlay(self):
        return self.nav.snapshot()["overlay"]

    @property
    def toast(self):
        return self.nav.snapshot()["toast"]

    def item(self, i):
        return self.page["items"][i]


START, STATUS = 0, 1


# ── what the page shows ──────────────────────────────────────────────────────
def test_opening_the_page_asks_relay_and_offers_a_start_when_no_race_runs():
    app = App({"/race/status": [NO_RACE]})
    assert len(app.http.to("/race/status")) == 1
    assert app.page["title"] == "Serwer wyścigu" and app.page["kind"] == "menu"
    assert app.item(START) == {"label": "Uruchom wyścig", "detail": "ID r1124-1405 · kierowca szymon",
                               "enabled": True}
    assert app.item(STATUS)["label"] == "Stan na serwerze"
    assert app.item(STATUS)["detail"] == "brak aktywnego wyścigu"


def test_until_relay_answers_the_page_says_it_is_checking_and_start_is_off():
    held = Held()
    app = App({"/race/status": [NO_RACE]}, spawn=held)
    assert app.item(STATUS)["detail"] == "sprawdzam…"
    assert app.item(START)["enabled"] is False
    app.press("OK")                                    # the cursor is on the start line
    assert app.overlay is None and app.http.to("/race/start") == []
    held.run()
    app.tick()
    assert app.item(STATUS)["detail"] == "brak aktywnego wyścigu" and app.item(START)["enabled"] is True


def test_a_race_already_on_the_server_is_shown_and_cannot_be_started_again():
    app = App({"/race/status": [READY]})
    assert app.item(STATUS)["detail"] == "r1124-1405 · gotowy, auto może wysyłać dane"
    assert app.item(START)["enabled"] is False
    assert app.item(START)["detail"] == "wyścig już jest na serwerze"


def test_no_network_is_shown_and_ok_on_the_status_line_asks_again():
    app = App({"/race/status": [OSError("Network is unreachable"), NO_RACE]})
    assert app.item(STATUS)["detail"] == "Brak połączenia z serwerem"
    assert app.item(START)["enabled"] is False
    app.press("Down", "OK")
    app.tick()
    assert app.item(STATUS)["detail"] == "brak aktywnego wyścigu" and app.item(START)["enabled"] is True


# ── starting ─────────────────────────────────────────────────────────────────
def test_ok_on_start_asks_first_and_no_sends_nothing():
    app = App({"/race/status": [NO_RACE], "/race/start": [STARTED]})
    app.press("OK")
    assert app.overlay["kind"] == "confirm"
    assert app.overlay["title"] == "Uruchomić wyścig na serwerze?"
    assert "r1124-1405" in app.overlay["message"] and "szymon" in app.overlay["message"]
    app.press("OK")                                    # "Nie" is preselected
    assert app.overlay is None and app.http.to("/race/start") == []


def test_yes_sends_the_ids_the_dialog_showed_even_if_the_minute_has_changed():
    app = App({"/race/status": [NO_RACE, STARTING], "/race/start": [STARTED]})
    app.press("OK")
    app.wall[0] = at(14, 6)                            # the driver took a while to answer
    app.press("Left", "OK")
    [call] = app.http.to("/race/start")
    assert call["json"] == {"raceId": "r1124-1405", "initialDriverId": "szymon", "config": {}}


def test_after_a_start_the_driver_is_told_and_the_page_shows_the_race_starting():
    app = App({"/race/status": [NO_RACE, STARTING], "/race/start": [STARTED]})
    app.press("OK", "Left", "OK")
    app.tick()
    assert app.toast == {"text": "Wyścig r1124-1405 startuje", "level": "ok"}
    assert app.item(STATUS)["detail"] == "r1124-1405 · startuje (kilka minut)"
    assert app.item(START)["enabled"] is False


def test_while_the_start_is_on_its_way_the_page_says_so():
    held = Held()
    app = App({"/race/status": [NO_RACE], "/race/start": [STARTED]}, spawn=held)
    held.run()
    app.tick()
    app.press("OK", "Left", "OK")
    assert app.item(START)["enabled"] is False and app.item(START)["detail"] == "wysyłam…"
    assert app.toast is None
    held.run()
    app.tick()
    assert app.toast == {"text": "Wyścig r1124-1405 startuje", "level": "ok"}


def test_a_refused_start_is_explained_in_a_dialog_and_the_race_in_the_way_is_shown():
    other = (200, {**READY[1], "raceId": "deptest8"})
    app = App({"/race/status": [NO_RACE, other],
               "/race/start": [(409, {"detail": "raceId does not match the active race"})]})
    app.press("OK", "Left", "OK")
    app.tick()
    assert app.overlay["kind"] == "message" and app.overlay["level"] == "error"
    assert app.overlay["title"] == "Nie uruchomiono wyścigu"
    assert app.overlay["message"] == "Na serwerze trwa inny wyścig"
    assert app.toast is None
    app.press("OK")
    assert app.item(STATUS)["detail"].startswith("deptest8 · gotowy")


def test_a_failed_race_can_be_tried_again_under_its_own_id():
    failed = (200, {**FAILED[1], "raceId": "r1124-1200"})
    app = App({"/race/status": [failed], "/race/start": [(202, {"raceId": "r1124-1200", "phase": "starting"})]})
    assert app.item(STATUS)["detail"] == "r1124-1200 · start się nie udał: terraform apply failed"
    assert app.item(START) == {"label": "Ponów uruchomienie", "detail": "ID r1124-1200 · kierowca szymon",
                               "enabled": True}
    app.press("OK", "Left", "OK")
    assert app.http.to("/race/start")[0]["json"]["raceId"] == "r1124-1200"


# ── waiting for the server ───────────────────────────────────────────────────
def test_a_starting_race_is_asked_about_again_every_poll_period_until_it_is_ready():
    app = App({"/race/status": [STARTING, STARTING, READY]})
    app.tick()                                            # the wait is counted from the first tick
    assert len(app.http.to("/race/status")) == 1
    app.tick(POLL_S - 1)
    assert len(app.http.to("/race/status")) == 1          # not yet
    app.tick(1)
    assert len(app.http.to("/race/status")) == 2
    app.tick(POLL_S)
    assert len(app.http.to("/race/status")) == 3
    app.tick()
    assert app.item(STATUS)["detail"] == "r1124-1405 · gotowy, auto może wysyłać dane"
    app.tick(POLL_S * 3)
    assert len(app.http.to("/race/status")) == 3          # ready: nothing left to wait for


def test_with_no_race_the_page_does_not_poll():
    app = App({"/race/status": [NO_RACE]})
    app.tick(POLL_S * 5)
    assert len(app.http.to("/race/status")) == 1


def test_a_refresh_that_fails_later_is_shown_beside_what_was_known():
    app = App({"/race/status": [STARTING, OSError("Network is unreachable")]})
    app.tick()
    app.tick(POLL_S)
    app.tick()
    assert app.item(STATUS)["detail"] == "r1124-1405 · startuje (kilka minut) · Brak połączenia z serwerem"


# ── the way in: Ustawienia › Serwer wyścigu ──────────────────────────────────
class Status:
    def status(self):
        return {"car": "Toyota Corolla", "gpsFix": False, "gpsSats": 0, "obd": False, "alarm": "", "sources": {}}


def settings(server_race):
    """The app's own menu, opened on Ustawienia (the last tile)."""
    deps = AppDeps("corolla_hev", "Toyota Corolla", None, Status(), None, None, None, None, None,
                   server_race=server_race)
    nav = Navigator(AppScreens(deps).home())
    for _ in range(5):
        nav.handle("Right")
    nav.handle("OK")
    assert nav.snapshot()["base"]["title"] == "Ustawienia"
    return nav


def line(nav):
    [item] = [i for i in nav.snapshot()["base"]["items"] if i["label"] == "Serwer wyścigu"]
    return item


def open_line(nav):
    """The cursor down to Serwer wyścigu, then OK."""
    labels = [i["label"] for i in nav.snapshot()["base"]["items"]]
    for _ in range(labels.index("Serwer wyścigu")):
        nav.handle("Down")
    nav.handle("OK")


def test_ustawienia_has_the_server_race_line_and_it_opens_the_page():
    http = Http({"/oauth/token": [token_answer()], "/race/status": [NO_RACE]})
    client, _ = make(http)
    nav = settings(ServerRace(client, active_profile=lambda: "Szymon", spawn=now_run))
    assert line(nav) == {"label": "Serwer wyścigu", "detail": "", "enabled": True}
    assert http.calls == []                               # nothing is asked until the page is opened
    open_line(nav)
    assert nav.snapshot()["base"]["title"] == "Serwer wyścigu"
    assert len(http.to("/race/status")) == 1


def test_back_on_ustawienia_the_line_says_what_the_server_is_doing():
    http = Http({"/oauth/token": [token_answer()], "/race/status": [STARTING]})
    client, _ = make(http)
    nav = settings(ServerRace(client, active_profile=lambda: "Szymon", spawn=now_run))
    open_line(nav)
    nav.handle("Cancel")
    assert line(nav)["detail"] == "r1124-1405 · startuje (kilka minut)"


def test_without_a_way_to_reach_relay_the_line_is_greyed_out():
    assert line(settings(None)) == {"label": "Serwer wyścigu", "detail": "niedostępne", "enabled": False}
