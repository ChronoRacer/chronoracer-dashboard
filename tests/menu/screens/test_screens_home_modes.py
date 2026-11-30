"""
Main menu and the mode screens, driven through the Navigator with fakes:
in a drive/race the keys only switch layouts, acknowledge alarms, or ask to
end — and ending saves the session and goes back to the main menu.
"""
import pytest

from backend.modes.base import ModeResult
from backend.menu.screens.factory import AppDeps, AppScreens
from backend.menu.screens.modes import summary_text
from backend.menu.navigator import Navigator
from backend.timing.base import LapResult
from backend.tracks.model import Gate, Track

POZNAN = Track("poznan", "Tor Poznań", Gate((52.4170, 16.8105), (52.4172, 16.8109)),
               centerline=((52.4171, 16.8107), (52.4180, 16.8150), (52.4200, 16.8120)),
               length_m=4083.0)


class FakeDash:
    def __init__(self):
        self.sent, self.editable, self.alarm = [], None, False

    def send(self, action):
        self.sent.append(action)
        if action in ("OK", "Cancel"):
            self.alarm = False

    def ack_pending(self):
        return self.alarm

    def set_editable(self, editable):
        self.editable = editable

    def level(self):
        return "rest"

    def open_layout(self, index): ...
    def save_layout(self): ...


class FakeStatus:
    def status(self):
        return {"car": "Toyota Corolla", "gpsFix": True, "gpsSats": 12, "obd": True, "alarm": ""}


class FakeSessions:
    def __init__(self):
        self.log = []

    def begin(self, info):
        self.log.append(("begin", info.kind, info.track_name))

    def end(self):
        self.log.append(("end",))


class Tracks:
    def __init__(self, tracks=()):
        self.tracks = {t.id: t for t in tracks}

    def list(self):
        return [t.info() for t in self.tracks.values()]

    def get(self, track_id):
        return self.tracks.get(track_id)


class FakeTimer:
    def __init__(self):
        self.sink = None
        self.armed_track = None

    def arm(self, track, sink):
        self.armed_track, self.sink = track, sink

    def disarm(self):
        self.armed_track = None

    def on_sample(self, sample): ...


class FakeFeed:
    def __init__(self):
        self.listeners = []

    def add_listener(self, fn):
        self.listeners.append(fn)

    def remove_listener(self, fn):
        self.listeners.remove(fn)


class NullSink:
    def reset(self, track): ...
    def lap_started(self, lap, t): ...
    def sector_completed(self, lap, sector, sector_time, t): ...
    def lap_completed(self, result): ...
    def progress(self, lap, distance_m, fraction, delta_s): ...


@pytest.fixture
def app():
    clock = [1000.0]
    deps = AppDeps("corolla_hev", "Toyota Corolla", FakeDash(), FakeStatus(), FakeSessions(),
                   Tracks([POZNAN]), FakeTimer(), FakeFeed(), NullSink(), clock=lambda: clock[0])
    screens = AppScreens(deps)
    nav = Navigator(screens.home())
    return nav, deps, clock


def _base(nav):
    return nav.snapshot()["base"]


def test_home_tiles_and_status(app):
    nav, _, _ = app
    home = _base(nav)
    assert home["kind"] == "home" and home["title"] == "Menu"
    assert [i["id"] for i in home["items"]] == ["drive", "race", "tracks", "car", "sessions", "settings"]
    assert home["items"][3]["detail"] == "Toyota Corolla"
    assert home["status"]["gpsSats"] == 12
    nav.handle("Left")
    assert _base(nav)["index"] == 5
    nav.handle("Cancel")
    nav.handle("Menu")
    assert len(nav.screens) == 1                      # the root stays


def test_drive_only_switches_layouts_and_acks(app):
    nav, deps, clock = app
    nav.handle("OK")                                   # Jazda
    mode = _base(nav)
    assert mode["kind"] == "mode" and mode["mode"] == "drive" and mode["startedAt"] == 1000.0
    assert deps.dash.editable is False and deps.sessions.log == [("begin", "drive", None)]
    for action in ("Up", "Down", "config:+1", "text:3", "text:a", "Left", "OK"):
        nav.handle(action)
    assert deps.dash.sent == ["Up", "Down", "config:+1", "config:2"]
    deps.dash.alarm = True
    nav.handle("Cancel")                               # acknowledges, doesn't ask to end
    assert deps.dash.sent[-1] == "Cancel" and nav.snapshot()["overlay"] is None
    deps.dash.alarm = True
    nav.handle("OK")
    assert deps.dash.sent[-1] == "OK"


def test_ending_a_drive_saves_and_returns_home(app):
    nav, deps, clock = app
    nav.handle("OK")
    nav.handle("Cancel")
    dialog = nav.snapshot()["overlay"]
    assert dialog["kind"] == "confirm" and dialog["title"] == "Zakończyć jazdę?" and dialog["index"] == 1
    nav.handle("OK")                                   # "Nie" is preselected
    assert _base(nav)["kind"] == "mode" and deps.sessions.log[-1][0] == "begin"
    clock[0] += 1421
    nav.handle("Menu")
    nav.handle("Left")
    nav.handle("OK")                                   # "Tak"
    assert _base(nav)["kind"] == "home" and deps.sessions.log[-1] == ("end",)
    assert nav.snapshot()["toast"] == {"text": "Zapisano jazdę · 23:41", "level": "ok"}


def test_race_pick_then_race_then_home(app):
    nav, deps, clock = app
    nav.handle("Right")
    nav.handle("OK")                                   # Wyścig
    pick = _base(nav)
    assert pick["kind"] == "list" and pick["rows"][0]["cells"]["name"] == "Tor Poznań"
    assert pick["detail"]["lines"][0] == {"label": "Auto", "value": "Toyota Corolla"}
    assert pick["preview"]["gates"][0]["label"] == "S/M" and len(pick["preview"]["line"]) == 3
    nav.handle("OK")
    race = _base(nav)
    assert race["kind"] == "mode" and race["mode"] == "race"
    assert race["track"] == {"name": "Tor Poznań", "sectors": 1}
    assert deps.timer.armed_track is POZNAN and deps.sessions.log == [("begin", "race", "Tor Poznań")]
    deps.timer.sink.lap_completed(LapResult(1, 102.31, (102.31,), True, 102.31, 0.0, 102.31))
    clock[0] += 600
    nav.handle("Cancel")
    nav.handle("Up")
    nav.handle("OK")
    assert len(nav.screens) == 1 and deps.timer.armed_track is None   # straight back to the menu
    assert nav.snapshot()["toast"]["text"] == "Zapisano wyścig · 10:00 · 1 okrążenie · najlepsze 1:42.31"


def test_race_with_no_tracks(app):
    nav, deps, _ = app
    deps.tracks.tracks.clear()
    nav.handle("Right")
    nav.handle("OK")
    pick = _base(nav)
    assert pick["rows"] == [] and pick["empty"] == "Brak torów. Dodaj tor w zakładce Tory."
    nav.handle("OK")
    assert _base(nav)["kind"] == "list"


def test_app_shutdown_in_a_mode_ends_the_session(app):
    nav, deps, _ = app
    nav.handle("OK")
    nav.close()
    assert deps.sessions.log[-1] == ("end",)


@pytest.mark.parametrize("result, text", [
    (ModeResult("drive", 1421), "Zapisano jazdę · 23:41"),
    (ModeResult("race", 3725, 12, 102.31), "Zapisano wyścig · 1:02:05 · 12 okrążeń · najlepsze 1:42.31"),
    (ModeResult("race", 60, 0, None), "Zapisano wyścig · 1:00 · 0 okrążeń"),
])
def test_summary_text(result, text):
    assert summary_text(result) == text
