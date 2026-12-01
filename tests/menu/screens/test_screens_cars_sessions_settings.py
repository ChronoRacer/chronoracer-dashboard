"""
Samochód, Sesje and Ustawienia, driven through the Navigator from the main
menu with small fakes for the ports: a car change asks first, saves the
choice and restarts (never without the save); sessions are only read; the
settings edit profiles, layouts and thresholds through
their ports, and the layout editor keeps the layout keys away from the dash.
"""
import json
import re
import time
import types
from dataclasses import replace

import pytest

from backend.app.ports import AppOption, ChannelLimit, LayoutInfo
from backend.cars.catalog import CarCatalog
from backend.menu.screens.cars import source_state
from backend.menu.screens.factory import AppDeps, AppScreens
from backend.sessions.model import LapRecord, SessionSummary
from backend.menu.navigator import Navigator

TILES = ["drive", "race", "tracks", "car", "sessions", "settings"]
COROLLA = "Toyota Corolla 2.0 Hybrid 2023"
MX5 = "Mazda MX-5 NC 2.0 2007"


def at(day: int, hour: int, minute: int) -> float:
    """A local wall-clock time in October 2026 (the screens show local time)."""
    return time.mktime((2026, 10, day, hour, minute, 0, 0, 0, -1))


# ── fakes ────────────────────────────────────────────────────────────────────
class Dash:
    """The gauge dash as the editor sees it: OK at rest selects a slot, OK on
    a slot opens the module's menu, ESC steps back; an alarm on screen takes
    OK/ESC first. layout_saves counts the editor's own save_layout() only."""

    def __init__(self):
        self.sent, self.opened, self.layout_saves = [], [], 0
        self.editable = None
        self.lvl = "rest"
        self.alarm = False

    def send(self, action):
        self.sent.append(action)
        if self.alarm and action in ("OK", "Cancel"):
            self.alarm = False
        elif self.lvl == "rest" and action == "OK":
            self.lvl = "section"
        elif self.lvl == "section" and action in ("OK", "Cancel"):
            self.lvl = "module" if action == "OK" else "rest"
        elif self.lvl == "module" and action == "Cancel":
            self.lvl = "section"

    def ack_pending(self):
        return self.alarm

    def set_editable(self, editable):
        self.editable = editable

    def level(self):
        return self.lvl

    def open_layout(self, index):
        self.opened.append(index)

    def save_layout(self):
        self.layout_saves += 1


class Status:
    def __init__(self):
        self.value = {"car": COROLLA, "gpsFix": True, "gpsSats": 14, "obd": True, "alarm": "",
                      "sources": {"toyota_poll": True, "racebox": True}}

    def status(self):
        return dict(self.value)


class Selection:
    def __init__(self, log):
        self.log, self.error = log, None

    def load(self):
        return None

    def save(self, car_id):
        if self.error is not None:
            raise self.error
        self.log.append(("save", car_id))


class Restarter:
    def __init__(self, log):
        self.log = log

    def restart(self):
        self.log.append(("restart",))


class Sessions:
    """SessionRepository in memory (newest first, as the real one)."""

    def __init__(self, sessions=(), laps=None):
        self.sessions = list(sessions)
        self.lap_records = dict(laps or {})
        self.deleted = []
        self.delete_error = None

    def list(self, limit=200):
        return self.sessions[:limit]

    def laps(self, session_id):
        return list(self.lap_records.get(session_id, []))

    def delete(self, session_id):
        if self.delete_error is not None:
            raise self.delete_error
        self.deleted.append(session_id)
        before = len(self.sessions)
        self.sessions = [s for s in self.sessions if s.id != session_id]
        return len(self.sessions) < before


class Exporter:
    """SessionExporter fake: `files` says what export() would write for a
    session; what it wrote is exported() until delete()."""

    def __init__(self):
        self.calls = []
        self.files = {}
        self.written = {}
        self.deleted = []
        self.error = None
        self.delete_error = None

    def export(self, session_id):
        self.calls.append(session_id)
        if self.error is not None:
            raise self.error
        files = dict(self.files.get(session_id, {}))
        if files:
            self.written[session_id] = list(files.values())
        return files

    def exported(self):
        return {sid: list(paths) for sid, paths in self.written.items()}

    def delete(self, session_id):
        if self.delete_error is not None:
            raise self.delete_error
        self.deleted.append(session_id)
        return self.written.pop(session_id, [])


class Profiles:
    """ProfilesPort as DriverProfilesPort behaves: unique names; neither the
    active profile nor "Default" can be deleted."""

    def __init__(self, names, active):
        self.names, self.current = list(names), active

    def profiles(self):
        return list(self.names)

    def active(self):
        return self.current

    def activate(self, name):
        self.current = name

    def create(self, name):
        if name in self.names:
            return "Profil o tej nazwie już istnieje"
        self.names.append(name)
        return None

    def delete(self, name):
        if name == self.current:
            return "Nie można usunąć aktywnego profilu"
        if name == "Default":
            return "Profilu Default nie można usunąć"
        self.names.remove(name)
        return None


class Layouts:
    """LayoutsPort as DriverLayoutsPort behaves: a new layout copies the
    active one and becomes active; names are unique; the last one stays."""

    def __init__(self, items, active):
        self.items, self.current = list(items), active
        self.fail = None

    def layouts(self):
        return list(self.items)

    def active_index(self):
        return self.current

    def _taken(self, name, skip=-1):
        return any(i != skip and info.name.casefold() == name.casefold() for i, info in enumerate(self.items))

    def add(self, name):
        if self._taken(name):
            return "Układ o tej nazwie już istnieje"
        self.items.append(LayoutInfo(name, self.items[self.current].modules))
        self.current = len(self.items) - 1
        return None

    def rename(self, index, name):
        if self._taken(name, skip=index):
            return "Układ o tej nazwie już istnieje"
        self.items[index] = LayoutInfo(name, self.items[index].modules)
        return None

    def delete(self, index):
        if len(self.items) <= 1:
            return "To jedyny układ — nie można go usunąć"
        if self.fail:
            return self.fail
        del self.items[index]
        self.current = min(self.current, len(self.items) - 1)
        return None


class Limits:
    def __init__(self, channels):
        self.items = list(channels)
        self.applied = []
        self.error = None

    def channels(self):
        return list(self.items)

    def apply(self, key, warning, alarm):
        self.applied.append((key, warning, alarm))
        if self.error:
            return self.error
        self.items = [replace(c, warning=warning, alarm=alarm) if c.key == key else c for c in self.items]
        return None


# ── data ─────────────────────────────────────────────────────────────────────
COOLANT = ChannelLimit("coolant_temp", "Temp. płynu", "°C", 105.0, 113.0, 40.0, 130.0, "high")
OIL = ChannelLimit("oil_pressure", "Ciśnienie oleju", "bar", 1.5, 1.0, 0.0, 8.0, "low")
FUEL = ChannelLimit("fuel_level", "Paliwo", "%", None, 10.0, 0.0, 100.0, "low")
VOLTAGE = ChannelLimit("voltage", "Napięcie", "V", None, None, 10.0, 16.0, "low")
INTAKE = ChannelLimit("intake_temp", "Temp. powietrza", "°C", None, None, -20.0, 80.0, "high")

OPEN = SessionSummary(4, "race", "corolla_hev", None, at(7, 15, 0), None, 0, None)
RACE = SessionSummary(3, "race", "corolla_hev", "Tor Poznań", at(7, 14, 5), at(7, 14, 5) + 2472, 22, 102.31)
DRIVE = SessionSummary(2, "drive", "corolla_hev", None, at(7, 11, 20), at(7, 11, 20) + 1421, 0, None)
RECORDED_DRIVE = SessionSummary(5, "drive", "corolla_hev", None, at(7, 16, 0), at(7, 16, 0) + 600, 0, None, True)
OLD = SessionSummary(1, "drive", "mx5_2019", None, at(6, 18, 2), at(6, 18, 2) + 3725, 0, None)
RACE_LAPS = [LapRecord(1, 108.02, (33.10, 41.88, 33.04), True, 0.0),
             LapRecord(2, 102.31, (31.24, 40.00, 31.07), True, 0.0),
             LapRecord(3, 103.90, (31.60, None, None), False, 0.0)]


def _catalog(tmp_path):
    cars = tmp_path / "cars"
    cars.mkdir()
    for car_id, data in {
        "corolla_hev": {"name": COROLLA, "sources": [{"type": "toyota_poll"}, {"type": "racebox"}]},
        "mx5_nc": {"name": MX5, "sources": [{"type": "mx5_can_sniff"}, {"type": "racebox"},
                                            {"type": "tpms_rtl433"}]},
        "sim": {"name": "Symulator", "hidden": True, "sources": [{"type": "sim"}]},
    }.items():
        (cars / f"{car_id}.json").write_text(json.dumps(data))
    return CarCatalog(str(tmp_path))


class Night:
    """NightPort fake: the dash's night mode as a switch."""
    def __init__(self): self.on = False
    def is_on(self): return self.on
    def set(self, on): self.on = bool(on)


SWITCH = (("0", "wył."), ("1", "wł."))
FLUSH = (("0.25", "0,25 s"), ("0.5", "0,5 s"), ("1", "1 s"), ("2", "2 s"))


class Options:
    """OptionsPort fake: saved values against what this run uses."""

    def __init__(self):
        self.running = {"DRIVE_STORE_ENABLED": "0", "KAFKA_ENABLED": "0", "KAFKA_FLUSH_INTERVAL": "0.5"}
        self.saved = dict(self.running)
        self.locked = set()
        self.log = []
        self.error = None

    def options(self):
        labels = {"DRIVE_STORE_ENABLED": "Zapis danych z czujników", "KAFKA_ENABLED": "Wysyłka do Chronoracer",
                  "KAFKA_FLUSH_INTERVAL": "Wysyłka do Chronoracer co"}
        out = []
        for key, label in labels.items():
            choices = FLUSH if key == "KAFKA_FLUSH_INTERVAL" else SWITCH
            value = self.saved[key]
            out.append(AppOption(key, label, choices, value, dict(choices)[value], value != self.running[key],
                                 key in self.locked))
        return out

    def set(self, key, value):
        if self.error is not None:
            raise self.error
        self.log.append(("set", key, value))
        self.saved[key] = value

    def restart(self):
        self.log.append(("restart",))


@pytest.fixture
def app(tmp_path):
    log = []
    a = types.SimpleNamespace(
        log=log, dash=Dash(), status=Status(), selection=Selection(log), restarter=Restarter(log),
        sessions=Sessions([OPEN, RACE, DRIVE, OLD], {3: RACE_LAPS}), exporter=Exporter(),
        profiles=Profiles(["Default", "Szymon", "Ania"], "Szymon"),
        layouts=Layouts([LayoutInfo("Wyścig", ("Prędkość", "Obroty", "Okrążenia")),
                         LayoutInfo("Silnik", ("Temp. płynu", "Olej", "Napięcie")),
                         LayoutInfo("Opony", ("Opony", "Mapa", "Paliwo"))], active=1),
        limits=Limits([COOLANT, OIL, FUEL, VOLTAGE, INTAKE]), cars=_catalog(tmp_path),
        night=Night(), options=Options())
    deps = AppDeps("corolla_hev", COROLLA, a.dash, a.status, None, None, None, None, None,
                   session_repo=a.sessions, session_exporter=a.exporter, cars=a.cars, car_selection=a.selection,
                   restarter=a.restarter, profiles=a.profiles, layouts=a.layouts, limits=a.limits,
                   night=a.night, options=a.options)
    a.nav = Navigator(AppScreens(deps).home())
    return a


def _base(nav):
    return nav.snapshot()["base"]


def _overlay(nav):
    return nav.snapshot()["overlay"]


def _toast(nav):
    return nav.snapshot()["toast"]


def open_tile(nav, tile):
    for _ in range(TILES.index(tile)):
        nav.handle("Right")
    nav.handle("OK")


def open_setting(nav, entry):
    """Ustawienia › entry (0 profiles, 1 layouts, 2 thresholds)."""
    open_tile(nav, "settings")
    for _ in range(entry):
        nav.handle("Down")
    nav.handle("OK")


def type_text(nav, text, clear=0):
    for _ in range(clear):
        nav.handle("text:backspace")
    for ch in text:
        nav.handle("text:space" if ch == " " else f"text:{ch}")


def _cells(page, *keys):
    return [tuple(r["cells"][k] for k in keys) + (r["tag"],) for r in page["rows"]]


# ── Samochód ─────────────────────────────────────────────────────────────────
def test_car_list_marks_the_car_in_use_and_shows_its_sources(app):
    open_tile(app.nav, "car")
    page = _base(app.nav)
    assert page["kind"] == "list" and page["title"] == "Samochód"
    assert _cells(page, "name", "state") == [(MX5, "", ""), (COROLLA, "wybrane", "active")]   # no hidden sim
    assert page["index"] == 1                                # the cursor starts on the car in use
    assert page["detail"] == {"title": COROLLA, "lines": [
        {"label": "OBD (vLinker)", "value": "dane są"},
        {"label": "GPS RaceBox", "value": "fix, 14 sat."},
        {"label": "Kanały", "value": "5"}]}
    app.status.value.update(obd=False, gpsFix=False, gpsSats=0, sources={"toyota_poll": False, "racebox": True})
    assert [line["value"] for line in _base(app.nav)["detail"]["lines"][:2]] == ["brak danych", "bez fixa"]
    app.status.value.update(sources={"toyota_poll": True, "racebox": False})
    assert [line["value"] for line in _base(app.nav)["detail"]["lines"][:2]] == ["dane są", "brak danych"]
    app.nav.handle("Up")
    assert _base(app.nav)["detail"] == {"title": MX5, "lines": [   # another car: its sources, no live state
        {"label": "CAN Mazdy (nasłuch)", "value": ""},
        {"label": "GPS RaceBox", "value": ""},
        {"label": "czujniki ciśnienia opon", "value": ""}]}


@pytest.mark.parametrize("source", ["toyota_poll", "mx5_can_sniff", "analog_addons",
                                    "tpms_rtl433", "future_source"])
def test_each_source_says_whether_it_delivers(source):
    """Per source, from the status provider: with several car-data sources
    (the MX-5's CAN sniffer, add-ons, TPMS) one talking says nothing about
    the others."""
    assert source_state(source, {"sources": {source: True}}) == "dane są"
    assert source_state(source, {"sources": {source: False, "other": True}}) == "brak danych"
    assert source_state(source, {"sources": {}}) == "brak danych"


def test_the_gps_source_shows_its_fix():
    on = {"racebox": True}
    assert source_state("racebox", {"sources": on, "gpsFix": True, "gpsSats": 9}) == "fix, 9 sat."
    assert source_state("racebox", {"sources": on, "gpsFix": False, "gpsSats": 3}) == "bez fixa"
    assert source_state("racebox", {"sources": {"racebox": False}, "gpsFix": True, "gpsSats": 9}) == "brak danych"


def test_the_car_panel_follows_the_sources_without_a_key_press(app):
    """The car screen is live: a source going quiet reaches the screen on the
    next tick, not on the next key."""
    seen = []
    app.nav.add_listener(seen.append)
    open_tile(app.nav, "car")
    app.status.value.update(obd=False, sources={"toyota_poll": False, "racebox": True})
    before = len(seen)
    app.nav.tick(1.0)
    assert len(seen) == before + 1
    assert seen[-1]["base"]["detail"]["lines"][0] == {"label": "OBD (vLinker)", "value": "brak danych"}


def test_ok_on_the_car_in_use_changes_nothing(app):
    open_tile(app.nav, "car")
    app.nav.handle("OK")
    assert _toast(app.nav)["text"] == "To auto jest już wybrane" and _overlay(app.nav) is None
    assert app.log == []


def test_another_car_asks_then_saves_the_choice_and_restarts(app):
    nav = app.nav
    open_tile(nav, "car")
    nav.handle("Up")
    nav.handle("OK")
    dialog = _overlay(nav)
    assert dialog["kind"] == "confirm" and dialog["title"] == "Zmienić auto?"
    assert dialog["message"] == f"Aplikacja uruchomi się ponownie jako: {MX5}."
    nav.handle("OK")                                         # "Nie" is preselected
    assert app.log == [] and _overlay(nav) is None
    nav.handle("OK")
    nav.handle("Left")
    nav.handle("OK")                                         # "Tak"
    assert app.log == [("save", "mx5_nc"), ("restart",)]


def test_a_car_choice_that_cannot_be_saved_does_not_restart(app):
    nav = app.nav
    app.selection.error = OSError(30, "Read-only file system")
    open_tile(nav, "car")
    nav.handle("Up")
    nav.handle("OK")
    nav.handle("Left")
    nav.handle("OK")
    dialog = _overlay(nav)
    assert dialog["kind"] == "message" and dialog["level"] == "error"
    assert "Read-only file system" in dialog["message"]
    assert app.log == []


# ── Sesje ────────────────────────────────────────────────────────────────────
def test_session_list_newest_first_with_the_selected_session_beside(app):
    nav = app.nav
    open_tile(nav, "sessions")
    page = _base(nav)
    assert page["title"] == "Sesje"
    assert [(c["label"], c["align"]) for c in page["columns"]] == [
        ("Data", "left"), ("Typ", "left"), ("Tor", "left"), ("Czas", "right"), ("Okr.", "right"),
        ("Najlepsze", "right"), ("CSV", "left")]
    assert sum(c["width"] for c in page["columns"]) == pytest.approx(1.0)
    assert _cells(page, "date", "kind", "track", "time", "laps", "best", "csv") == [
        ("07.10 15:00", "Wyścig", "—", "trwa", "0", "—", "", ""),
        ("07.10 14:05", "Wyścig", "Tor Poznań", "41:12", "22", "1:42.31", "", ""),
        ("07.10 11:20", "Jazda", "—", "23:41", "—", "—", "", ""),
        ("06.10 18:02", "Jazda", "—", "1:02:05", "—", "—", "", "")]
    assert page["detail"] == {"title": "Wyścig", "lines": [
        {"label": "Auto", "value": COROLLA},
        {"label": "Początek", "value": "07.10 15:00"},
        {"label": "Koniec", "value": "trwa"},
        {"label": "Okrążenia", "value": "brak"},
        {"label": "Dane z czujników", "value": "brak"},
        {"label": "Pliki CSV", "value": "brak"}]}
    assert page["hint"] == "↑↓ wybierz · OK otwórz · ESC wróć"
    nav.handle("Down")
    assert _base(nav)["detail"] == {"title": "Wyścig · Tor Poznań", "lines": [
        {"label": "Auto", "value": COROLLA},
        {"label": "Początek", "value": "07.10 14:05"},
        {"label": "Koniec", "value": "07.10 14:46"},
        {"label": "Okrążenia", "value": "22"},
        {"label": "Dane z czujników", "value": "brak"},
        {"label": "Pliki CSV", "value": "brak"}]}
    assert _base(nav)["hint"] == "↑↓ wybierz · OK otwórz · ESC wróć"
    nav.handle("Down")
    assert _base(nav)["detail"]["lines"][3] == {"label": "Okrążenia", "value": "brak"}
    nav.handle("Up")
    nav.handle("Up")
    nav.handle("Up")                                         # wraps to the oldest: a car no longer in cars/
    assert _base(nav)["detail"]["title"] == "Jazda"
    assert _base(nav)["detail"]["lines"][0] == {"label": "Auto", "value": "mx5_2019"}
    for key in ("Left", "Right", "Menu"):                    # every action is in the session's own menu
        nav.handle(key)
    assert _overlay(nav) is None and len(_base(nav)["rows"]) == 4 and app.exporter.calls == []


def _items(page):
    return [(i["label"], i["detail"], i["enabled"]) for i in page["items"]]


def open_session(nav, downs):
    """Sesje, `downs` rows down, OK: the session's own menu."""
    open_tile(nav, "sessions")
    for _ in range(downs):
        nav.handle("Down")
    nav.handle("OK")


def test_ok_opens_the_session_with_its_laps_files_and_deleting_it(app):
    nav = app.nav
    open_session(nav, 1)                                     # the race at Tor Poznań
    page = _base(nav)
    assert (page["kind"], page["title"]) == ("menu", "Wyścig · 07.10 14:05")
    assert _items(page) == [("Okrążenia", "22", True), ("Dodaj pliki CSV", "okrążenia", True),
                            ("Usuń sesję", "na stałe, z plikami CSV", True)]
    nav.handle("OK")                                         # Okrążenia
    assert _base(nav)["title"] == "Okrążenia" and _base(nav)["kind"] == "list"
    assert nav.snapshot()["crumbs"] == ["Menu", "Sesje", "Wyścig · 07.10 14:05", "Okrążenia"]
    nav.handle("Cancel")
    assert _base(nav)["kind"] == "menu"
    nav.handle("Cancel")
    assert _base(nav)["title"] == "Sesje" and _base(nav)["index"] == 1


def test_a_session_without_laps_or_values_has_them_greyed_out(app):
    nav = app.nav
    open_session(nav, 2)                                     # Jazda 07.10 11:20: a drive never has laps
    page = _base(nav)
    assert page["title"] == "Jazda · 07.10 11:20"
    assert _items(page) == [("Okrążenia", "brak", False), ("Dodaj pliki CSV", "brak danych do zapisania", False),
                            ("Usuń sesję", "na stałe, z plikami CSV", True)]
    assert page["index"] == 2                                # the cursor starts on what can be done
    nav.handle("Up")
    nav.handle("OK")
    nav.handle("Up")
    nav.handle("OK")                                         # neither greyed-out item opens anything
    assert _base(nav)["kind"] == "menu" and len(nav.screens) == 3 and app.exporter.calls == []


def test_a_session_still_going_cannot_be_deleted(app):
    nav = app.nav
    open_session(nav, 0)                                     # the race with no end
    assert _items(_base(nav))[2] == ("Usuń sesję", "sesja trwa", False)
    nav.handle("Up")                                         # wraps to Usuń sesję
    nav.handle("OK")
    assert _overlay(nav) is None and app.sessions.deleted == []


def test_adding_the_files_of_a_race_turns_the_item_into_deleting_them(app):
    nav = app.nav
    app.exporter.files[3] = {"laps": "/home/pi/dash/obd_logs/drive_3_laps.csv"}
    open_session(nav, 1)
    nav.handle("Down")
    nav.handle("OK")                                         # Dodaj pliki CSV
    assert app.exporter.calls == [3]
    over = _overlay(nav)
    assert (over["kind"], over["title"], over["level"]) == ("message", "Zapisano pliki CSV", "info")
    assert over["message"] == "Okrążenia: obd_logs/drive_3_laps.csv"
    nav.handle("OK")
    page = _base(nav)
    assert page["kind"] == "menu" and page["index"] == 1
    assert _items(page)[1] == ("Usuń pliki CSV", "drive_3_laps.csv", True)
    nav.handle("Cancel")
    page = _base(nav)
    assert page["rows"][1]["cells"]["csv"] == "tak"
    assert page["detail"]["lines"][-1] == {"label": "Pliki CSV", "value": "zapisane"}


def test_adding_the_files_of_a_race_recorded_with_values(app):
    nav = app.nav
    app.sessions.sessions[1] = replace(RACE, has_values=True)
    app.exporter.files[3] = {"laps": "/home/pi/dash/obd_logs/drive_3_laps.csv",
                             "values": "/home/pi/dash/obd_logs/drive_3_wide.csv"}
    open_session(nav, 1)
    assert _items(_base(nav))[1] == ("Dodaj pliki CSV", "okrążenia, dane z czujników", True)
    nav.handle("Down")
    nav.handle("OK")
    assert _overlay(nav)["message"] == ("Okrążenia: obd_logs/drive_3_laps.csv\n"
                                        "Dane z czujników: obd_logs/drive_3_wide.csv")
    nav.handle("OK")
    assert _items(_base(nav))[1] == ("Usuń pliki CSV", "drive_3_laps.csv, drive_3_wide.csv", True)


def test_adding_the_files_of_a_drive_recorded_with_values(app):
    nav = app.nav
    app.sessions.sessions.insert(0, RECORDED_DRIVE)
    app.exporter.files[5] = {"values": "/home/pi/dash/obd_logs/drive_5_wide.csv"}
    open_session(nav, 0)
    assert _items(_base(nav))[1] == ("Dodaj pliki CSV", "dane z czujników", True)
    assert _base(nav)["index"] == 1                          # laps are greyed out: the cursor starts here
    nav.handle("OK")
    assert app.exporter.calls == [5]
    assert _overlay(nav)["message"] == "Dane z czujników: obd_logs/drive_5_wide.csv"


def test_files_that_cannot_be_written_are_reported(app):
    nav = app.nav
    app.exporter.error = OSError(28, "No space left on device")
    open_session(nav, 1)
    nav.handle("Down")
    nav.handle("OK")
    over = _overlay(nav)
    assert (over["title"], over["level"]) == ("Nie zapisano plików", "error")
    assert "No space left on device" in over["message"]
    nav.handle("OK")
    assert _items(_base(nav))[1][0] == "Dodaj pliki CSV"


def test_deleting_the_files_asks_first_and_keeps_the_session(app):
    nav = app.nav
    app.exporter.written[3] = ["/home/pi/dash/obd_logs/drive_3_laps.csv"]
    open_session(nav, 1)
    nav.handle("Down")
    nav.handle("OK")                                         # Usuń pliki CSV
    over = _overlay(nav)
    assert (over["kind"], over["title"]) == ("confirm", "Usunąć pliki CSV?")
    assert over["message"] == "drive_3_laps.csv\nSesja zostaje w aucie, pliki można dodać od nowa."
    nav.handle("OK")                                         # "Nie" is preselected
    assert app.exporter.deleted == [] and _overlay(nav) is None
    nav.handle("OK")
    nav.handle("Left")
    nav.handle("OK")                                         # Tak
    assert app.exporter.deleted == [3] and app.sessions.deleted == [] and app.exporter.calls == []
    assert _toast(nav) == {"text": "Usunięto pliki CSV", "level": "ok"}
    assert _items(_base(nav))[1] == ("Dodaj pliki CSV", "okrążenia", True)
    nav.handle("Cancel")
    assert _base(nav)["rows"][1]["cells"]["csv"] == "" and len(_base(nav)["rows"]) == 4


def test_files_that_cannot_be_deleted_are_reported(app):
    nav = app.nav
    app.exporter.written[3] = ["/home/pi/dash/obd_logs/drive_3_laps.csv"]
    app.exporter.delete_error = PermissionError(13, "Permission denied")
    open_session(nav, 1)
    nav.handle("Down")
    nav.handle("OK")
    nav.handle("Left")
    nav.handle("OK")
    over = _overlay(nav)
    assert (over["title"], over["level"]) == ("Nie usunięto plików", "error")
    assert "Permission denied" in over["message"]


def test_deleting_a_session_asks_once_then_removes_it_and_its_files(app):
    nav = app.nav
    app.exporter.written[3] = ["/home/pi/dash/obd_logs/drive_3_laps.csv"]
    open_session(nav, 1)
    nav.handle("Up")                                         # wraps to Usuń sesję
    nav.handle("OK")
    over = _overlay(nav)
    assert (over["kind"], over["title"]) == ("confirm", "Usunąć sesję na stałe?")
    assert over["message"] == ("Wyścig · 07.10 14:05: okrążenia, dane z czujników i pliki CSV znikną z auta. "
                               "Tego nie da się cofnąć.")
    nav.handle("OK")                                         # "Nie" is preselected
    assert app.sessions.deleted == [] and app.exporter.deleted == [] and _base(nav)["kind"] == "menu"
    nav.handle("OK")
    nav.handle("Left")
    nav.handle("OK")                                         # Tak
    assert app.exporter.deleted == [3] and app.sessions.deleted == [3]
    page = _base(nav)
    assert page["title"] == "Sesje" and _overlay(nav) is None
    assert [r["cells"]["date"] for r in page["rows"]] == ["07.10 15:00", "07.10 11:20", "06.10 18:02"]
    assert _toast(nav) == {"text": "Usunięto sesję", "level": "ok"}


def test_files_that_cannot_be_deleted_keep_the_session(app):
    nav = app.nav
    app.exporter.written[3] = ["/home/pi/dash/obd_logs/drive_3_laps.csv"]
    app.exporter.delete_error = PermissionError(13, "Permission denied")
    open_session(nav, 1)
    nav.handle("Up")
    nav.handle("OK")
    nav.handle("Left")
    nav.handle("OK")
    over = _overlay(nav)
    assert (over["title"], over["level"]) == ("Nie usunięto sesji", "error") and "Permission denied" in over["message"]
    assert app.sessions.deleted == []


def test_a_store_that_cannot_be_written_is_reported(app):
    nav = app.nav
    app.sessions.delete_error = OSError(30, "Read-only file system")
    open_session(nav, 1)
    nav.handle("Up")
    nav.handle("OK")
    nav.handle("Left")
    nav.handle("OK")
    assert _overlay(nav)["title"] == "Nie usunięto sesji"
    nav.handle("OK")
    nav.handle("Cancel")
    assert len(_base(nav)["rows"]) == 4


def test_no_sessions_yet(app):
    app.sessions.sessions.clear()
    open_tile(app.nav, "sessions")
    page = _base(app.nav)
    assert page["rows"] == [] and page["index"] == -1 and page["empty"] == "Brak zapisanych sesji"
    app.nav.handle("OK")
    assert _base(app.nav)["title"] == "Sesje"


def test_session_laps_with_sectors_best_lap_and_a_lap_without_sectors(app):
    nav = app.nav
    open_session(nav, 1)                                     # the race at Tor Poznań
    nav.handle("OK")                                         # Okrążenia
    page = _base(nav)
    assert page["kind"] == "list" and page["title"] == "Okrążenia"
    assert [(c["label"], c["align"]) for c in page["columns"]] == [
        ("Okr.", "right"), ("Czas", "right"), ("S1", "right"), ("S2", "right"), ("S3", "right"), ("", "left")]
    assert sum(c["width"] for c in page["columns"]) == pytest.approx(1.0)
    assert _cells(page, "lap", "time", "s1", "s2", "s3", "valid") == [
        ("1", "1:48.02", "33.10", "41.88", "33.04", "", ""),
        ("2", "1:42.31", "31.24", "40.00", "31.07", "najlepsze", "best"),
        ("3", "1:43.90", "31.60", "—", "—", "bez sektorów", "dim")]
    assert page["detail"] is None and page["preview"] is None    # the table gets the full width
    nav.handle("Cancel")
    nav.handle("Cancel")
    assert _base(nav)["title"] == "Sesje" and _base(nav)["index"] == 1


@pytest.mark.parametrize("sectors, labels", [
    (0, []), (1, ["S1"]), (5, ["S1", "S2", "S3", "S4", "S5"]), (7, ["S1", "S2", "S3", "S4", "S5"])])
def test_session_lap_columns_follow_the_sector_count(app, sectors, labels):
    app.sessions.lap_records[3] = [LapRecord(1, 95.0, tuple([19.0] * sectors), True, 0.0)]
    open_tile(app.nav, "sessions")
    app.nav.handle("Down")                                   # the race at Tor Poznań
    app.nav.handle("OK")
    app.nav.handle("OK")
    columns = _base(app.nav)["columns"]
    assert [c["label"] for c in columns] == ["Okr.", "Czas"] + labels + [""]
    assert sum(c["width"] for c in columns) == pytest.approx(1.0) and min(c["width"] for c in columns) >= 0.1


def test_laps_read_when_the_screen_opens_may_be_gone(app):
    """The list counted laps the store no longer gives: the laps screen
    opens empty and says so."""
    app.sessions.lap_records[3] = []
    open_tile(app.nav, "sessions")
    app.nav.handle("Down")
    app.nav.handle("OK")
    app.nav.handle("OK")
    page = _base(app.nav)
    assert page["title"] == "Okrążenia"
    assert page["rows"] == [] and page["empty"] == "Brak okrążeń w tej sesji"


# ── Ustawienia ───────────────────────────────────────────────────────────────
def test_settings_details_are_current_whenever_the_menu_is_back(app):
    nav = app.nav
    open_tile(nav, "settings")
    page = _base(nav)
    assert page["kind"] == "menu" and page["title"] == "Ustawienia"
    assert [(i["label"], i["detail"], i["enabled"]) for i in page["items"]] == [
        ("Profil kierowcy", "Szymon", True), ("Układy zegarów", "3 układy", True),
        ("Progi alarmów", "5 kanałów", True), ("Tryb nocny", "wyłączony", True),
        ("Serwer wyścigu", "niedostępne", False), ("Opcje aplikacji", "", True)]
    nav.handle("OK")                                         # Profil kierowcy
    nav.handle("Down")                                       # Ania
    nav.handle("OK")
    nav.handle("OK")                                         # Ustaw jako aktywny
    nav.handle("Cancel")
    assert _base(nav)["items"][0]["detail"] == "Ania"
    nav.handle("Down")
    nav.handle("OK")                                         # Układy zegarów
    nav.handle("Down")
    nav.handle("Down")                                       # from the active layout to "+ Nowy układ"
    nav.handle("OK")
    nav.handle("OK")                                         # the suggested name
    app.limits.items.pop()
    nav.handle("Cancel")
    page = _base(nav)
    assert page["index"] == 1
    assert [i["detail"] for i in page["items"]] == ["Ania", "4 układy", "4 kanały", "wyłączony", "niedostępne", ""]


def test_night_mode_toggles_from_settings(app):
    nav = app.nav
    open_tile(nav, "settings")
    for _ in range(3):
        nav.handle("Down")                                   # Tryb nocny
    assert _base(nav)["items"][3] == {"label": "Tryb nocny", "detail": "wyłączony", "enabled": True}
    nav.handle("OK")
    assert app.night.on is True
    page = _base(nav)
    assert page["title"] == "Ustawienia" and page["index"] == 3   # a switch, not a sub-screen
    assert page["items"][3]["detail"] == "włączony"
    nav.handle("OK")
    assert app.night.on is False and _base(nav)["items"][3]["detail"] == "wyłączony"


def test_settings_entries_without_a_port_are_off(app):
    deps = AppDeps("corolla_hev", COROLLA, app.dash, app.status, None, None, None, None, None,
                   cars=app.cars, car_selection=app.selection, restarter=app.restarter,
                   profiles=app.profiles, layouts=app.layouts)
    nav = Navigator(AppScreens(deps).home())
    open_tile(nav, "settings")
    assert [i["enabled"] for i in _base(nav)["items"]] == [True, True, False, False, False, False]
    nav.handle("Up")
    nav.handle("OK")
    assert _base(nav)["title"] == "Ustawienia" and _toast(nav) is None
    nav.handle("Cancel")
    nav.handle("Left")
    nav.handle("Left")
    nav.handle("OK")                                         # Samochód without the channel count
    assert [line["label"] for line in _base(nav)["detail"]["lines"]] == ["OBD (vLinker)", "GPS RaceBox"]


# ── Ustawienia › Profil kierowcy ─────────────────────────────────────────────
def test_profiles_list_and_a_new_profile(app):
    nav = app.nav
    open_setting(nav, 0)
    page = _base(nav)
    assert page["title"] == "Profil kierowcy"
    assert _cells(page, "name", "state") == [("Default", "", ""), ("Szymon", "aktywny", "active"),
                                             ("Ania", "", ""), ("+ Nowy profil", "", "action")]
    assert page["index"] == 1
    nav.handle("Down")
    nav.handle("Down")
    nav.handle("OK")
    text = _base(nav)
    assert (text["kind"], text["title"], text["prompt"], text["maxLength"], text["text"]) == (
        "text", "Nowy profil", "Nazwa profilu kierowcy", 20, "")
    type_text(nav, "Ania")
    nav.handle("OK")
    assert _base(nav)["kind"] == "text" and _base(nav)["error"] == "Profil o tej nazwie już istnieje"
    type_text(nav, " K")
    nav.handle("OK")
    page = _base(nav)
    assert page["title"] == "Profil kierowcy" and page["rows"][page["index"]]["cells"]["name"] == "Ania K"
    assert _toast(nav) == {"text": "Dodano profil: Ania K", "level": "ok"}
    assert app.profiles.names == ["Default", "Szymon", "Ania", "Ania K"]


def test_activate_another_profile(app):
    nav = app.nav
    open_setting(nav, 0)
    nav.handle("Down")
    nav.handle("OK")
    menu = _base(nav)
    assert menu["kind"] == "menu" and menu["title"] == "Ania"
    assert [(i["label"], i["enabled"]) for i in menu["items"]] == [("Ustaw jako aktywny", True),
                                                                   ("Usuń profil", True)]
    nav.handle("OK")
    assert app.profiles.current == "Ania"
    page = _base(nav)
    assert page["title"] == "Profil kierowcy" and [r["tag"] for r in page["rows"]] == ["", "", "active", "action"]
    assert _toast(nav) == {"text": "Aktywny profil: Ania", "level": "ok"}


def test_the_active_profile_can_be_neither_activated_nor_deleted(app):
    nav = app.nav
    open_setting(nav, 0)
    nav.handle("OK")                                         # Szymon, the active one
    assert [i["enabled"] for i in _base(nav)["items"]] == [False, False]
    nav.handle("OK")
    nav.handle("Down")
    nav.handle("OK")
    assert _base(nav)["title"] == "Szymon" and _overlay(nav) is None
    assert app.profiles.names == ["Default", "Szymon", "Ania"] and app.profiles.current == "Szymon"


def test_delete_a_profile_after_asking(app):
    nav = app.nav
    open_setting(nav, 0)
    nav.handle("Down")
    nav.handle("OK")
    nav.handle("Down")
    nav.handle("OK")                                         # Usuń profil
    assert _overlay(nav)["kind"] == "confirm" and _overlay(nav)["title"] == "Usunąć profil?"
    nav.handle("Left")
    nav.handle("OK")
    assert app.profiles.names == ["Default", "Szymon"]
    assert _base(nav)["title"] == "Profil kierowcy" and _toast(nav) == {"text": "Usunięto profil: Ania",
                                                                       "level": "ok"}


def test_a_profile_the_dash_will_not_delete(app):
    nav = app.nav
    open_setting(nav, 0)
    nav.handle("Up")                                         # Default
    nav.handle("OK")
    nav.handle("Down")
    nav.handle("OK")
    nav.handle("Left")
    nav.handle("OK")
    dialog = _overlay(nav)
    assert (dialog["kind"], dialog["level"], dialog["message"]) == (
        "message", "error", "Profilu Default nie można usunąć")
    nav.handle("OK")
    assert _base(nav)["title"] == "Default" and "Default" in app.profiles.names


# ── Ustawienia › Układy zegarów ──────────────────────────────────────────────
def test_layouts_list(app):
    open_setting(app.nav, 1)
    page = _base(app.nav)
    assert page["title"] == "Układy zegarów"
    assert [(c["label"], c["align"]) for c in page["columns"]] == [("Nr", "right"), ("Nazwa", "left"),
                                                                  ("Moduły", "left")]
    assert _cells(page, "nr", "name", "modules") == [
        ("1", "Wyścig", "Prędkość · Obroty · Okrążenia", ""),
        ("2", "Silnik", "Temp. płynu · Olej · Napięcie", "active"),
        ("3", "Opony", "Opony · Mapa · Paliwo", ""),
        ("", "+ Nowy układ", "", "action")]
    assert page["index"] == 1


def test_a_new_layout_is_a_copy_of_the_active_one(app):
    nav = app.nav
    open_setting(nav, 1)
    nav.handle("Down")
    nav.handle("Down")
    nav.handle("OK")                                         # + Nowy układ
    text = _base(nav)
    assert (text["kind"], text["title"], text["maxLength"], text["text"]) == ("text", "Nowy układ", 20, "Układ 4")
    type_text(nav, "Silnik", clear=7)
    nav.handle("OK")
    assert _base(nav)["error"] == "Układ o tej nazwie już istnieje"
    type_text(nav, "Deszcz", clear=6)
    nav.handle("OK")
    page = _base(nav)
    assert page["rows"][3]["cells"]["name"] == "Deszcz" and page["rows"][3]["tag"] == "active"
    assert page["rows"][3]["cells"]["modules"] == "Temp. płynu · Olej · Napięcie" and page["index"] == 3
    assert _toast(nav) == {"text": "Dodano układ: Deszcz", "level": "ok"}


def test_rename_a_layout_and_land_on_the_list(app):
    nav = app.nav
    open_setting(nav, 1)
    nav.handle("OK")                                         # Silnik
    menu = _base(nav)
    assert menu["title"] == "Silnik"
    assert [(i["label"], i["enabled"]) for i in menu["items"]] == [
        ("Edytuj zegary", True), ("Zmień nazwę", True), ("Usuń układ", True)]
    nav.handle("Down")
    nav.handle("OK")
    assert _base(nav)["title"] == "Zmień nazwę" and _base(nav)["text"] == "Silnik"
    type_text(nav, "Wyścig", clear=6)
    nav.handle("OK")
    assert _base(nav)["error"] == "Układ o tej nazwie już istnieje"
    type_text(nav, "Tor", clear=6)
    nav.handle("OK")
    page = _base(nav)
    assert page["title"] == "Układy zegarów" and page["rows"][1]["cells"]["name"] == "Tor"
    assert app.layouts.items[1].name == "Tor"
    assert _toast(nav) == {"text": "Zmieniono nazwę: Tor", "level": "ok"}


def test_delete_a_layout_after_asking(app):
    nav = app.nav
    open_setting(nav, 1)
    nav.handle("Down")                                       # Opony
    nav.handle("OK")
    nav.handle("Up")                                         # wraps to Usuń układ
    nav.handle("OK")
    assert _overlay(nav)["title"] == "Usunąć układ?"
    nav.handle("Left")
    nav.handle("OK")
    assert [i.name for i in app.layouts.items] == ["Wyścig", "Silnik"]
    assert _base(nav)["title"] == "Układy zegarów"
    assert _toast(nav) == {"text": "Usunięto układ: Opony", "level": "ok"}


def test_a_layout_the_dash_will_not_delete(app):
    nav = app.nav
    app.layouts.fail = "Nie udało się usunąć układu"
    open_setting(nav, 1)
    nav.handle("OK")
    nav.handle("Up")
    nav.handle("OK")
    nav.handle("Left")
    nav.handle("OK")
    dialog = _overlay(nav)
    assert (dialog["kind"], dialog["level"], dialog["message"]) == ("message", "error", "Nie udało się usunąć układu")
    assert len(app.layouts.items) == 3


def test_the_only_layout_cannot_be_deleted(app):
    nav = app.nav
    app.layouts.items, app.layouts.current = app.layouts.items[:1], 0
    open_setting(nav, 1)
    nav.handle("OK")
    assert _base(nav)["items"][2]["enabled"] is False
    nav.handle("Up")
    nav.handle("OK")
    assert _overlay(nav) is None and len(app.layouts.items) == 1


def _profile_switched_meanwhile(app):
    """The active driver profile changes meanwhile: the same positions hold other layouts."""
    app.layouts.items = [LayoutInfo("Deszcz", ("Prędkość",)), LayoutInfo("Noc", ("Obroty",)),
                         LayoutInfo("Kwalifikacje", ("Okrążenia",))]


@pytest.mark.parametrize("item", ["edit", "delete"])
def test_a_layout_menu_left_open_while_the_profile_changed_touches_nothing(app, item):
    nav = app.nav
    open_setting(nav, 1)
    nav.handle("OK")                                         # Silnik's menu
    _profile_switched_meanwhile(app)
    if item == "delete":
        nav.handle("Up")                                     # Usuń układ
        nav.handle("OK")
        nav.handle("Left")                                   # Tak
    nav.handle("OK")
    dialog = _overlay(nav)
    assert (dialog["kind"], dialog["level"]) == ("message", "error")
    assert dialog["message"] == "Lista układów zmieniła się — wybierz układ jeszcze raz"
    assert [i.name for i in app.layouts.items] == ["Deszcz", "Noc", "Kwalifikacje"] and app.dash.opened == []
    nav.handle("OK")
    assert _base(nav)["title"] == "Układy zegarów"
    assert [r["cells"]["name"] for r in _base(nav)["rows"]][:3] == ["Deszcz", "Noc", "Kwalifikacje"]


def test_renaming_a_layout_after_the_profile_changed_is_refused(app):
    nav = app.nav
    open_setting(nav, 1)
    nav.handle("OK")
    nav.handle("Down")
    nav.handle("OK")                                         # Zmień nazwę (Silnik)
    _profile_switched_meanwhile(app)
    type_text(nav, "Tor", clear=6)
    nav.handle("OK")
    assert _base(nav)["error"] == "Lista układów zmieniła się — wybierz układ jeszcze raz"
    assert [i.name for i in app.layouts.items] == ["Deszcz", "Noc", "Kwalifikacje"]


# ── Ustawienia › Układy zegarów › Edytuj zegary ──────────────────────────────
def _open_editor(app, index=1):
    open_setting(app.nav, 1)                                 # the cursor starts on the active layout (1)
    for _ in range(index - 1):
        app.nav.handle("Down")
    app.nav.handle("OK")
    app.nav.handle("OK")                                     # Edytuj zegary


def test_the_editor_opens_the_layout_with_editing_on(app):
    _open_editor(app, index=2)                               # Opony
    page = _base(app.nav)
    assert (page["kind"], page["title"], page["layout"]) == ("layout_editor", "Edycja: Opony", "Opony")
    assert page["hint"] == "OK wybierz slot · ESC zapisz i wyjdź"
    assert app.dash.opened == [2] and app.dash.editable is True


def test_at_rest_the_editor_never_switches_the_layout(app):
    _open_editor(app)
    for action in ("Up", "Down", "config:+1", "text:3", "Left", "Right"):
        app.nav.handle(action)
    assert app.dash.sent == [] and _base(app.nav)["kind"] == "layout_editor"


def test_editing_keys_go_to_the_dash_and_esc_at_rest_saves_and_leaves(app):
    nav, dash = app.nav, app.dash
    _open_editor(app)
    nav.handle("OK")                                         # select a slot
    assert dash.sent == ["OK"]
    assert _base(nav)["hint"] == "←→ slot · ↑↓ moduł · OK menu modułu · ESC zapisz"
    for action in ("Right", "Up", "Down", "Left", "Menu", "config:-1", "OK"):
        nav.handle(action)
    assert dash.sent == ["OK", "Right", "Up", "Down", "Left", "OK"]   # + and layout keys never reach it
    assert _base(nav)["hint"] == "↑↓ ←→ kanał · OK/ESC zamknij"
    nav.handle("Cancel")                                     # module menu → slot
    nav.handle("Cancel")                                     # slot → rest (the real dash saves by itself)
    assert _base(nav)["kind"] == "layout_editor" and dash.layout_saves == 0
    nav.handle("Cancel")                                     # at rest: save and leave
    assert dash.layout_saves == 1 and dash.editable is False
    assert _base(nav)["title"] == "Układy zegarów" and _toast(nav) == {"text": "Zapisano układ", "level": "ok"}


def test_plus_at_rest_also_saves_and_leaves(app):
    _open_editor(app)
    app.nav.handle("Menu")
    assert app.dash.layout_saves == 1 and _base(app.nav)["title"] == "Układy zegarów"


def test_esc_at_rest_acknowledges_an_alarm_first(app):
    _open_editor(app)
    app.dash.alarm = True
    app.nav.handle("Cancel")
    assert app.dash.sent == ["Cancel"] and _base(app.nav)["kind"] == "layout_editor"
    app.nav.handle("Cancel")
    assert app.dash.layout_saves == 1 and _base(app.nav)["title"] == "Układy zegarów"


def test_closing_the_app_in_the_editor_switches_editing_off(app):
    _open_editor(app)
    assert _base(app.nav)["kind"] == "layout_editor" and app.dash.editable is True
    app.nav.close()
    assert app.dash.editable is False and app.dash.layout_saves == 0


# ── Ustawienia › Progi alarmów ───────────────────────────────────────────────
def test_threshold_list(app):
    open_setting(app.nav, 2)
    page = _base(app.nav)
    assert page["title"] == "Progi alarmów"
    assert [(c["label"], c["align"]) for c in page["columns"]] == [
        ("Kanał", "left"), ("Jednostka", "left"), ("Ostrzeżenie", "right"), ("Alarm", "right")]
    assert _cells(page, "label", "unit", "warning", "alarm") == [
        ("Temp. płynu", "°C", "105", "113", ""),
        ("Ciśnienie oleju", "bar", "1,5", "1,0", ""),
        ("Paliwo", "%", "brak", "10", ""),
        ("Napięcie", "V", "brak", "brak", ""),
        ("Temp. powietrza", "°C", "brak", "brak", "")]


def test_edit_thresholds_and_save_through_the_port(app):
    nav = app.nav
    open_setting(nav, 2)
    nav.handle("OK")                                         # Temp. płynu
    page = _base(nav)
    assert page["kind"] == "value_edit" and page["title"] == "Temp. płynu"
    assert page["fields"] == [{"label": "Ostrzeżenie", "value": "105", "unit": "°C"},
                              {"label": "Alarm", "value": "113", "unit": "°C"}]
    nav.handle("Right")
    nav.handle("Down")
    nav.handle("Left")
    nav.handle("OK")
    assert app.limits.applied == [("coolant_temp", 106.0, 112.0)]
    page = _base(nav)
    assert page["title"] == "Progi alarmów" and page["rows"][0]["cells"]["warning"] == "106"
    assert page["rows"][0]["cells"]["alarm"] == "112" and _toast(nav)["text"] == "Zapisano"


def test_a_refused_threshold_keeps_the_editor_with_the_reason(app):
    nav = app.nav
    app.limits.error = "Ostrzeżenie musi być niżej niż alarm"
    open_setting(nav, 2)
    nav.handle("OK")
    nav.handle("OK")
    page = _base(nav)
    assert page["kind"] == "value_edit" and page["error"] == "Ostrzeżenie musi być niżej niż alarm"
    nav.handle("Cancel")
    assert _base(nav)["rows"][0]["cells"]["warning"] == "105"


def test_a_small_range_steps_by_a_tenth_down_to_no_threshold(app):
    nav = app.nav
    open_setting(nav, 2)
    nav.handle("Down")                                       # Ciśnienie oleju, 0–8 bar
    nav.handle("OK")
    nav.handle("Right")
    assert _base(nav)["fields"][0]["value"] == "1,6"
    nav.handle("Down")
    for _ in range(11):
        nav.handle("Left")                                   # 1,0 → 0,0 → brak
    assert _base(nav)["fields"][1]["value"] == "brak"
    nav.handle("OK")
    assert app.limits.applied == [("oil_pressure", 1.6, None)]


def test_a_missing_threshold_starts_from_the_other_one_or_inside_the_range(app):
    nav = app.nav
    open_setting(nav, 2)
    nav.handle("Down")
    nav.handle("Down")                                       # Paliwo: no warning, alarm 10 %
    nav.handle("OK")
    nav.handle("Right")
    assert _base(nav)["fields"][0]["value"] == "10"
    nav.handle("Cancel")
    nav.handle("Down")                                       # Napięcie 10–16 V: neither
    nav.handle("OK")
    nav.handle("Right")
    value = _base(nav)["fields"][0]["value"]
    assert re.fullmatch(r"\d+,\d", value) and 10.0 <= float(value.replace(",", ".")) <= 16.0
    nav.handle("Cancel")
    nav.handle("Down")                                       # Temp. powietrza −20–80 °C: neither
    nav.handle("OK")
    nav.handle("Right")
    value = _base(nav)["fields"][0]["value"]
    assert re.fullmatch(r"-?\d+", value) and -20 <= int(value) <= 80


def test_a_stored_threshold_beyond_the_scale_steps_from_where_it_is(app):
    app.limits.items = [ChannelLimit("boost", "Doładowanie", "bar", 2.5, None, 0.0, 2.0, "high")]
    open_setting(app.nav, 2)
    app.nav.handle("OK")
    assert _base(app.nav)["fields"][0]["value"] == "2,5"
    app.nav.handle("Left")
    assert _base(app.nav)["fields"][0]["value"] == "2,4"      # one step, not a jump to the scale's end


def test_an_uncertain_lap_is_noted_and_never_the_best(app):
    app.sessions.lap_records[3] = [LapRecord(1, 88.0, (44.0, 44.0), False, 0.0, certain=False),
                                   LapRecord(2, 101.5, (50.0, 51.5), True, 0.0)]
    open_tile(app.nav, "sessions")
    app.nav.handle("Down")
    app.nav.handle("OK")
    app.nav.handle("OK")
    assert _cells(_base(app.nav), "lap", "valid") == [("1", "niepewny pomiar", "dim"), ("2", "najlepsze", "best")]


def test_a_car_pinned_by_car_profile_is_not_switched_from_the_menu(app):
    """With CAR_PROFILE set, a restart would come back as the same car: the
    menu says so instead of saving a choice and restarting for nothing."""
    deps = AppDeps("corolla_hev", COROLLA, app.dash, app.status, None, None, None, None, None,
                   cars=app.cars, car_selection=app.selection, restarter=app.restarter, car_pinned=True)
    nav = Navigator(AppScreens(deps).home())
    open_tile(nav, "car")
    nav.handle("Up")                                         # the MX-5
    nav.handle("OK")
    dialog = _overlay(nav)
    assert dialog["kind"] == "message" and dialog["title"] == "Nie można zmienić auta"
    assert "CAR_PROFILE" in dialog["message"]
    assert app.log == []                                     # nothing saved, no restart


# ── Opcje aplikacji ──────────────────────────────────────────────────────────
def open_options(nav):
    open_tile(nav, "settings")
    for _ in range(5):
        nav.handle("Down")
    nav.handle("OK")


def _items_of(page):
    return [(i["label"], i["detail"], i["enabled"]) for i in page["items"]]


def test_the_options_with_what_each_is_set_to_and_the_restart(app):
    open_options(app.nav)
    page = _base(app.nav)
    assert (page["kind"], page["title"]) == ("menu", "Opcje aplikacji")
    assert _items_of(page) == [("Zapis danych z czujników", "wył.", True), ("Wysyłka do Chronoracer", "wył.", True),
                               ("Wysyłka do Chronoracer co", "0,5 s", True),
                               ("Uruchom ponownie", "bez zmian", True)]


def test_ok_on_a_switch_flips_it_until_the_restart(app):
    nav = app.nav
    open_options(nav)
    nav.handle("OK")
    assert app.options.log == [("set", "DRIVE_STORE_ENABLED", "1")]
    items = _items_of(_base(nav))
    assert items[0] == ("Zapis danych z czujników", "wł. · po restarcie", True)
    assert items[-1] == ("Uruchom ponownie", "1 zmiana czeka", True)
    nav.handle("OK")                                         # back as it runs: nothing waits
    assert _items_of(_base(nav))[0] == ("Zapis danych z czujników", "wył.", True)
    nav.handle("OK")
    nav.handle("Cancel")
    assert _items_of(_base(nav))[-1] == ("Opcje aplikacji", "1 zmiana po restarcie", True)


def test_two_changes_wait_in_polish(app):
    nav = app.nav
    open_options(nav)
    nav.handle("OK")
    nav.handle("Down")
    nav.handle("OK")
    assert _items_of(_base(nav))[-1] == ("Uruchom ponownie", "2 zmiany czekają", True)


def test_a_choice_opens_its_list_and_the_pick_is_saved(app):
    nav = app.nav
    open_options(nav)
    nav.handle("Down")
    nav.handle("Down")
    nav.handle("OK")                                         # Wysyłka do Chronoracer co
    page = _base(nav)
    assert (page["kind"], page["title"]) == ("menu", "Wysyłka do Chronoracer co")
    assert _items_of(page) == [("0,25 s", "", True), ("0,5 s", "ustawione", True), ("1 s", "", True),
                               ("2 s", "", True)]
    assert page["index"] == 1                                # the cursor starts on what is set
    nav.handle("Down")
    nav.handle("OK")
    assert app.options.log == [("set", "KAFKA_FLUSH_INTERVAL", "1")]
    page = _base(nav)
    assert page["title"] == "Opcje aplikacji" and page["index"] == 2
    assert _items_of(page)[2] == ("Wysyłka do Chronoracer co", "1 s · po restarcie", True)


def test_restart_asks_first(app):
    nav = app.nav
    open_options(nav)
    nav.handle("OK")                                         # one change waits
    nav.handle("Up")                                         # wraps to Uruchom ponownie
    nav.handle("OK")
    over = _overlay(nav)
    assert (over["kind"], over["title"]) == ("confirm", "Uruchomić ponownie?")
    assert over["message"] == "Aplikacja uruchomi się ponownie z nowymi opcjami."
    nav.handle("OK")                                         # "Nie" is preselected
    assert app.options.log == [("set", "DRIVE_STORE_ENABLED", "1")]
    nav.handle("OK")
    nav.handle("Left")
    nav.handle("OK")
    assert app.options.log[-1] == ("restart",)


def test_an_option_that_cannot_be_saved_is_reported(app):
    nav = app.nav
    app.options.error = PermissionError(13, "Permission denied")
    open_options(nav)
    nav.handle("OK")
    over = _overlay(nav)
    assert (over["title"], over["level"]) == ("Nie zapisano opcji", "error") and "Permission denied" in over["message"]
    nav.handle("OK")
    assert _items_of(_base(nav))[0] == ("Zapis danych z czujników", "wył.", True)


def test_an_option_the_environment_sets_is_greyed_out(app):
    app.options.locked.add("KAFKA_ENABLED")
    open_options(app.nav)
    assert _items_of(_base(app.nav))[1] == ("Wysyłka do Chronoracer", "wył. · ustawione przy starcie", False)
    app.nav.handle("Down")
    app.nav.handle("OK")
    assert app.options.log == []


def test_without_options_the_line_is_greyed_out(app):
    deps = AppDeps("corolla_hev", COROLLA, app.dash, app.status, None, None, None, None, None)
    nav = Navigator(AppScreens(deps).home())
    open_tile(nav, "settings")
    assert _items_of(_base(nav))[-1] == ("Opcje aplikacji", "niedostępne", False)
