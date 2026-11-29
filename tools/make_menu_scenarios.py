#!/usr/bin/env python3
"""
make_menu_scenarios.py — sample states of every menu page, for building and
reviewing the QML (frontend/menu/) without the car: scenarios() and TIMING,
used by tests/menu/test_menu_qml.py and tools/render_menu.py.

Most states are snapshots of the REAL screens (backend/menu, backend/screens)
driven with fake data, so the QML is built against exactly what Python sends;
pages whose screens come later are written by hand to the spec
(docs/specs/2026-10-07-menu-glowne-design.md §5.5).

    ./venv/bin/python tools/make_menu_scenarios.py          # list the scenario names
    ./venv/bin/python tools/make_menu_scenarios.py home     # print one state as JSON
"""
import json
import math
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.ports import ServerRaceState  # noqa: E402
from backend.screens import maps  # noqa: E402
from backend.screens.factory import AppDeps, AppScreens  # noqa: E402
from backend.screens.server_race import ServerRaceScreen  # noqa: E402
from backend.menu.navigator import Navigator  # noqa: E402
from backend.menu.widgets import (Column, ConfirmDialog, InfoDialog, ListScreen, MenuItem,  # noqa: E402
                                   MenuScreen, Row, TextEntryScreen, ValueEditScreen, ValueField)
from backend.tracks import geo  # noqa: E402
from backend.tracks.model import Gate, Track  # noqa: E402

ORIGIN = (52.4170, 16.8105)


def circuit(n: int = 600, radius: float = 520.0) -> list:
    """A wiggly closed loop (~4 km) that reads like a circuit on the map."""
    proj = geo.LocalProjection(ORIGIN)
    pts = []
    for i in range(n):
        th = 2 * math.pi * i / n
        r = radius * (1 + 0.22 * math.sin(3 * th) + 0.08 * math.cos(5 * th + 0.6))
        pts.append(proj.to_latlon((1.45 * r * math.cos(th), 0.8 * r * math.sin(th))))
    return pts


def demo_track(name="Tor Poznań", track_id="tor-poznan", sectors=2) -> Track:
    line = circuit()
    proj = geo.LocalProjection(line[0])
    xy = [proj.to_xy(p) for p in line] + [proj.to_xy(line[0])]
    cum = geo.cumulative_lengths(xy)

    def gate_at(s):
        a, b = geo.gate_across(geo.point_at(xy, cum, s), geo.direction_at(xy, cum, s), 30.0)
        return Gate(proj.to_latlon(a), proj.to_latlon(b))

    gates = tuple(gate_at(cum[-1] * (i + 1) / (sectors + 1)) for i in range(sectors))
    return Track(track_id, name, gate_at(0.0), gates, tuple(line), round(cum[-1], 1), 12.0)


TRACKS = [demo_track(), demo_track("Kartodrom Bydgoszcz", "kartodrom-bydgoszcz", 3),
          demo_track("Silesia Ring", "silesia-ring", 4)]


class _Status:
    def __init__(self, **kw):
        self.s = {"car": "Toyota Corolla 2.0 Hybrid 2023", "gpsFix": True, "gpsSats": 14,
                  "obd": True, "alarm": ""}
        self.s.update(kw)

    def status(self):
        return dict(self.s)


class _Dash:
    def send(self, a): ...
    def ack_pending(self): return False
    def set_editable(self, e): ...
    def level(self): return "rest"
    def open_layout(self, i): ...
    def save_layout(self): ...


class _Sessions:
    def begin(self, info): ...
    def end(self): ...


class _Tracks:
    def list(self):
        return [t.info() for t in TRACKS]

    def get(self, tid):
        return next((t for t in TRACKS if t.id == tid), None)


class _Timer:
    def arm(self, track, sink): ...
    def disarm(self): ...
    def on_sample(self, s): ...


class _Feed:
    def add_listener(self, fn): ...
    def remove_listener(self, fn): ...


class _Sink:
    def reset(self, t): ...
    def lap_started(self, n, t): ...
    def sector_completed(self, n, s, st, t): ...
    def lap_completed(self, r): ...
    def progress(self, n, d, f, de): ...


class _ServerRace:
    """ServerRacePort with a fixed state; a start is refused when `refuse` says why."""

    def __init__(self, state, refuse=""):
        self.s, self.refuse = state, refuse

    def state(self): return self.s
    def refresh(self): ...
    def plan(self): return ("r1124-1405", "szymon")

    def start(self, race_id, driver_id):
        self.s = ServerRaceState(known=True, race_id="deptest8", phase="applied", ready=True,
                                 start_error=self.refuse)


def _app(status=None, tracks=True):
    deps = AppDeps("corolla_hev", "Toyota Corolla 2.0 Hybrid 2023", _Dash(), status or _Status(),
                   _Sessions(), _Tracks() if tracks else type("E", (), {"list": lambda s: [], "get": lambda s, i: None})(),
                   _Timer(), _Feed(), _Sink(), clock=lambda: 1791380700.0)
    return AppScreens(deps)


class _Table(ListScreen):
    def __init__(self, title, columns, rows, detail=None, preview=None, empty="Pusto", hint=None):
        super().__init__(title)
        self._c, self._r, self._d, self._p, self._e, self._h = columns, rows, detail, preview, empty, hint

    def columns(self):
        return self._c

    def load_rows(self):
        return self._r

    def detail(self, row):
        return self._d

    def preview(self, row):
        return self._p

    def empty_text(self):
        return self._e

    def hint(self):
        return self._h or super().hint()


def snap(nav):
    return nav.snapshot()


def scenarios() -> dict:
    out = {}
    app = _app()
    nav = Navigator(app.home())
    out["home"] = snap(nav)
    nav.toast("Zapisano jazdę · 23:41", "ok")
    out["home_toast"] = snap(nav)
    nav2 = Navigator(_app(_Status(gpsFix=False, gpsSats=3, obd=False, alarm="Temp. płynu: 114")).home())
    nav2.handle("Right")
    nav2.handle("Right")
    out["home_alarm"] = snap(nav2)

    nav = Navigator(app.home())
    nav.handle("Right")
    nav.handle("OK")
    out["race_pick"] = snap(nav)
    nav_e = Navigator(_app(tracks=False).home())
    nav_e.handle("Right")
    nav_e.handle("OK")
    out["race_pick_empty"] = snap(nav_e)

    nav = Navigator(app.home())
    nav.handle("OK")
    out["mode_drive"] = snap(nav)
    nav.handle("Cancel")
    out["mode_drive_confirm_end"] = snap(nav)
    nav = Navigator(app.home())
    nav.push(app.race(TRACKS[0]))
    out["mode_race"] = snap(nav)

    nav = Navigator(app.home())
    nav.push(MenuScreen("Ustawienia", [
        MenuItem("Profil kierowcy", lambda: None, "Test"),
        MenuItem("Układy zegarów", lambda: None, "7 układów"),
        MenuItem("Progi alarmów", lambda: None, "27 kanałów")]))
    out["menu_settings"] = snap(nav)

    nav = Navigator(app.home())
    nav.push(ServerRaceScreen(_ServerRace(ServerRaceState(known=True))))
    out["server_race_none"] = snap(nav)
    nav.handle("OK")
    out["server_race_confirm"] = snap(nav)
    nav = Navigator(app.home())
    nav.push(ServerRaceScreen(_ServerRace(ServerRaceState(known=True, race_id="r1124-1405", phase="starting"))))
    nav.handle("Down")
    out["server_race_starting"] = snap(nav)
    nav = Navigator(app.home())
    nav.push(ServerRaceScreen(_ServerRace(ServerRaceState(known=True), refuse="Na serwerze trwa inny wyścig")))
    nav.handle("OK")
    nav.handle("Left")
    nav.handle("OK")
    nav.tick(0.0)
    out["server_race_refused"] = snap(nav)

    nav = Navigator(app.home())
    nav.push(_Table("Tory",
                    [Column("name", "Nazwa", 0.46), Column("length", "Długość", 0.18, "right"),
                     Column("sectors", "Sektory", 0.14, "right"), Column("source", "Źródło", 0.22)],
                    [Row({"name": "+ Nagraj nowy tor", "length": "", "sectors": "", "source": ""}, "rec", "action"),
                     Row({"name": "+ Wgraj z pendrive’a", "length": "", "sectors": "", "source": ""}, "usb", "action")]
                    + [Row({"name": t.name, "length": maps_distance(t.length_m), "sectors": str(t.sector_count()),
                            "source": "nagrany"}, t.id) for t in TRACKS]
                    + [Row({"name": "Stary tor (bez linii)", "length": "—", "sectors": "3", "source": "ze starej wersji"},
                           "old", "dim")],
                    detail={"title": "Tor Poznań", "lines": [{"label": "Długość", "value": "4,08 km"},
                                                             {"label": "Sektory", "value": "3"},
                                                             {"label": "Utworzony", "value": "07.10 14:05"}]},
                    preview=maps.track_map(TRACKS[0])))
    nav.top.index = 2
    out["track_list"] = snap(nav)

    nav = Navigator(app.home())
    nav.push(_Table("Wgraj z pendrive’a", [Column("name", "Tor", 0.6), Column("length", "Długość", 0.2, "right"),
                                           Column("sectors", "Sektory", 0.2, "right")], [],
                    empty="Na pendrivie nie ma katalogu tracks/"))
    out["track_import_empty"] = snap(nav)

    t = TRACKS[0]
    out["track_detail"] = _page(nav, {
        "kind": "track_detail", "title": t.name, "hint": "↑↓ wybierz · OK wykonaj · ESC wróć",
        "map": maps.track_map(t),
        "info": [{"label": "Długość", "value": "4,08 km"}, {"label": "Sektory", "value": "3"},
                 {"label": "Źródło", "value": "nagrany"}, {"label": "Utworzony", "value": "07.10 14:05"}],
        "actions": [{"label": "Zmień nazwę", "enabled": True}, {"label": "Ustaw linie od nowa", "enabled": True},
                    {"label": "Usuń tor", "enabled": True}], "index": 0})
    proj = geo.LocalProjection(t.centerline[0])
    trace = [proj.to_xy(p) for p in t.centerline[:380]]
    out["track_record"] = _page(nav, {
        "kind": "track_record", "title": "Nagraj tor", "hint": "OK zatrzymaj · ESC przerwij",
        "state": "recording", "gpsFix": True, "gpsSats": 15, "points": 2741, "distance": "2,61 km",
        "elapsed": "1:48", "map": maps.polyline_map(trace, closed=False, car=trace[-1])})
    out["track_record_ready"] = _page(nav, {
        "kind": "track_record", "title": "Nagraj tor", "hint": "OK start · ESC wróć",
        "state": "ready", "gpsFix": False, "gpsSats": 4, "points": 0, "distance": "0 m",
        "elapsed": "0:00", "map": maps.polyline_map([], closed=False)})
    xy = [proj.to_xy(p) for p in t.centerline]
    cum = geo.cumulative_lengths(xy)
    sf = geo.gate_across(xy[0], geo.direction_at(xy, cum, 0.0), 30.0)
    mk = geo.gate_across(geo.point_at(xy, cum, 1250.0), geo.direction_at(xy, cum, 1250.0), 30.0)
    out["gate_editor"] = _page(nav, {
        "kind": "gate_editor", "title": "Ustaw linie", "hint": "←→ przesuń · ↑↓ krok · OK ustaw · + gotowe · ESC cofnij",
        "step": "Bramka sektora 1", "position": "1250 m z 4083 m", "stepSize": "25 m", "gates": 1,
        "map": maps.polyline_map(xy, closed=True, gates=[maps.gate_dict(sf[0], sf[1], "S/M", "start")],
                                 marker={"a": [round(mk[0][0], 1), round(mk[0][1], 1)],
                                         "b": [round(mk[1][0], 1), round(mk[1][1], 1)], "label": "1"})})

    nav = Navigator(app.home())
    nav.push(TextEntryScreen("Nowy tor", "Nazwa toru", lambda s: None, initial="Tor Poznań"))
    out["text"] = snap(nav)
    nav.handle("text:space")
    nav.top.error = "Tor o tej nazwie już istnieje"
    out["text_error"] = snap(nav)

    nav = Navigator(app.home())
    nav.push(ValueEditScreen("Temp. płynu", [
        ValueField("Ostrzeżenie", 105.0, 1.0, 40.0, 130.0, "°C"),
        ValueField("Alarm", 113.0, 1.0, 40.0, 130.0, "°C"),
    ], lambda v: None))
    out["value_edit"] = snap(nav)

    nav = Navigator(app.home())
    nav.push(_Table("Sesje", [Column("date", "Data", 0.2), Column("kind", "Typ", 0.14), Column("track", "Tor", 0.26),
                              Column("time", "Czas", 0.13, "right"), Column("laps", "Okr.", 0.1, "right"),
                              Column("best", "Najlepsze", 0.17, "right")],
                    [Row({"date": "07.10 14:05", "kind": "Wyścig", "track": "Tor Poznań", "time": "41:12",
                          "laps": "22", "best": "1:42.31"}, 4),
                     Row({"date": "07.10 11:20", "kind": "Jazda", "track": "—", "time": "23:41",
                          "laps": "—", "best": "—"}, 3),
                     Row({"date": "06.10 18:02", "kind": "Jazda", "track": "—", "time": "1:02:05",
                          "laps": "—", "best": "—"}, 2)],
                    detail={"title": "Wyścig · Tor Poznań", "lines": [
                        {"label": "Auto", "value": "Toyota Corolla 2.0 Hybrid 2023"},
                        {"label": "Początek", "value": "07.10 14:05"}, {"label": "Koniec", "value": "07.10 14:46"}]}))
    out["sessions"] = snap(nav)
    nav.push(_Table("Wyścig · 07.10 14:05", [Column("lap", "Okr.", 0.1, "right"), Column("time", "Czas", 0.18, "right"),
                                            Column("s1", "S1", 0.16, "right"), Column("s2", "S2", 0.16, "right"),
                                            Column("s3", "S3", 0.16, "right"), Column("valid", "", 0.24)],
                    [Row({"lap": "1", "time": "1:48.02", "s1": "33.10", "s2": "41.88", "s3": "33.04", "valid": ""}, 1),
                     Row({"lap": "2", "time": "1:42.31", "s1": "31.24", "s2": "40.00", "s3": "31.07", "valid": "najlepsze"}, 2, "best"),
                     Row({"lap": "3", "time": "1:43.90", "s1": "31.60", "s2": "—", "s3": "—", "valid": "bez sektorów"}, 3, "dim")]))
    out["session_detail"] = snap(nav)

    nav = Navigator(app.home())
    nav.push(_Table("Samochód", [Column("name", "Auto", 0.7), Column("state", "", 0.3)],
                    [Row({"name": "Mazda MX-5 NC 2.0 2007", "state": ""}, "mx5_nc"),
                     Row({"name": "Toyota Corolla 2.0 Hybrid 2023", "state": "wybrane"}, "corolla_hev", "active")],
                    detail={"title": "Toyota Corolla 2.0 Hybrid 2023", "lines": [
                        {"label": "OBD (vLinker)", "value": "dane są"}, {"label": "GPS RaceBox", "value": "fix, 14 sat."},
                        {"label": "Kanały", "value": "30"}]}))
    nav.top.index = 1
    out["cars"] = snap(nav)

    nav = Navigator(app.home())
    nav.push(_Table("Ustawienia", [Column("name", "Nazwa", 1.0)], []))
    nav.push(InfoDialog("Za krótki przejazd", "Nagrano 120 m. Nagraj całe okrążenie (co najmniej 200 m).", "error"))
    out["message_error"] = snap(nav)
    nav = Navigator(app.home())
    nav.push(ConfirmDialog("Usunąć tor?", "Tor Poznań zostanie usunięty z auta.", lambda: None))
    out["confirm_delete"] = snap(nav)

    out["layout_editor"] = _page(Navigator(app.home()), {
        "kind": "layout_editor", "title": "Edycja: Silnik", "layout": "Silnik", "level": "section",
        "hint": "↑↓ moduł · ←→ slot · OK menu modułu · ESC zapisz"})
    return out


def maps_distance(m):
    from backend.menu import formatting
    return formatting.distance(m)


def _page(nav, page: dict) -> dict:
    """A snapshot with a hand-written page on top of the menu."""
    return {"base": page, "overlay": None, "toast": None, "depth": 2, "crumbs": ["Menu", page["title"]]}


TIMING = {
    "race": {"armed": True, "trackName": "Tor Poznań", "lap": 5, "sectorCount": 3, "lapTimeText": "1:03.4",
             "lastLapText": "1:42.31", "bestLapText": "1:41.88", "deltaText": "−0.42", "newBest": False,
             "sectors": [{"label": "S1", "time": "31.24", "state": "done"},
                         {"label": "S2", "time": "40.00", "state": "current"},
                         {"label": "S3", "time": "31.07", "state": "previous"}]},
    "race_waiting": {"armed": True, "trackName": "Tor Poznań", "lap": 0, "sectorCount": 3, "lapTimeText": "—",
                     "lastLapText": "—", "bestLapText": "—", "deltaText": "—", "newBest": False,
                     "sectors": [{"label": f"S{i}", "time": "—", "state": "pending"} for i in (1, 2, 3)]},
    "race_new_best": {"armed": True, "trackName": "Tor Poznań", "lap": 6, "sectorCount": 5, "lapTimeText": "0:04.1",
                      "lastLapText": "1:41.02", "bestLapText": "1:41.02", "deltaText": "—", "newBest": True,
                      "sectors": [{"label": "S1", "time": "20.11", "state": "current"}]
                      + [{"label": f"S{i}", "time": "20.00", "state": "previous"} for i in (2, 3, 4, 5)]},
}


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    states = {**scenarios(), **{f"timing_{k}": v for k, v in TIMING.items()}}
    if not argv:
        print("\n".join(states))
        return 0
    print(json.dumps(states[argv[0]], ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
