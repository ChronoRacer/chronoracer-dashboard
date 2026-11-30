"""
Tory, end to end through the Navigator: record a lap, place the start/finish
and sector gates with the arrows, name it, save; rename, place the lines
again, delete; import from a source (name conflicts never overwrite).
Real SQLite repository and TrackRecorder; synthetic GPS.
"""
import math
from dataclasses import replace

import pytest

from backend.menu.screens.factory import AppDeps, AppScreens
from backend.menu.navigator import Navigator
from backend.gps.sample import GpsSample
from backend.tracks import geo
from backend.tracks.model import Gate, Track, TrackError
from backend.tracks.recorder import TrackRecorder
from backend.tracks.repository import SqliteTrackRepository

ORIGIN = (52.40, 16.80)
PROJ = geo.LocalProjection(ORIGIN)


def oval(step_m=2.0):
    """Two 300 m straights + two r = 60 m semicircles (~977 m), driven
    counter-clockwise from the middle of the bottom straight."""
    pts = []
    for i in range(int(150 / step_m)):
        pts.append((i * step_m, 0.0))
    for i in range(int(math.pi * 60 / step_m)):
        a = -math.pi / 2 + i * step_m / 60
        pts.append((150 + 60 * math.cos(a), 60 + 60 * math.sin(a)))
    for i in range(int(300 / step_m)):
        pts.append((150 - i * step_m, 120.0))
    for i in range(int(math.pi * 60 / step_m)):
        a = math.pi / 2 + i * step_m / 60
        pts.append((-150 + 60 * math.cos(a), 60 + 60 * math.sin(a)))
    for i in range(int(150 / step_m) + 1):
        pts.append((-150 + i * step_m, 0.0))
    return [PROJ.to_latlon(p) for p in pts]


class Status:
    def status(self):
        return {"car": "Toyota", "gpsFix": True, "gpsSats": 12, "obd": True, "alarm": ""}


class FakeSource:
    label = "Pendrive"

    def __init__(self, tracks=(), status=""):
        self.tracks = {f"/media/x/tracks/{t.id}.json": t for t in tracks}
        self._status = status
        self.scans = 0

    def available(self):
        self.scans += 1
        return [replace(t.info(), id=path) for path, t in self.tracks.items()]   # a file source: id = path

    def load(self, track_id):
        if track_id not in self.tracks:
            raise TrackError("Pliku toru nie ma już na pendrivie")
        return self.tracks[track_id]

    def status(self):
        return self._status

    def describe(self):
        return [("katalog", "tracks/"), ("pliki", "*.json (electra-track v1)")]


def _track(name="Tor Poznań", tid="tor-poznan"):
    a, b = geo.gate_across((0.0, 0.0), (1.0, 0.0), 30.0)
    return Track(tid, name, Gate(PROJ.to_latlon(a), PROJ.to_latlon(b)),
                 centerline=tuple(oval(5.0)), length_m=977.0, source="imported")


@pytest.fixture
def app(tmp_path):
    repo = SqliteTrackRepository(str(tmp_path / "tracks.db"))
    recorder = TrackRecorder()
    source = FakeSource()
    deps = AppDeps("corolla_hev", "Toyota", None, Status(), None, repo, None, None, None,
                   track_sources=[source], recorder=recorder, gate_length_m=30.0,
                   clock=lambda: 1791380700.0)
    screens = AppScreens(deps)
    nav = Navigator(screens.home())
    nav.push(screens.tracks())
    return nav, repo, recorder, source


def _base(nav):
    return nav.snapshot()["base"]


def _drive(recorder, points, t0=0.0):
    for i, (lat, lon) in enumerate(points):
        recorder.on_sample(GpsSample(t0 + i * 0.1, lat, lon, True, sats=12))


def test_list_has_actions_then_tracks(app):
    nav, repo, _, _ = app
    repo.save(_track())
    nav.top.refresh()
    rows = _base(nav)["rows"]
    assert [r["cells"]["name"] for r in rows] == ["+ Nagraj nowy tor", "+ Wgraj (pendrive)", "Tor Poznań"]
    assert [r["tag"] for r in rows] == ["action", "action", ""]
    nav.handle("Up")                                         # wraps to the track
    page = _base(nav)
    assert page["preview"]["gates"][0]["label"] == "S/M" and page["detail"]["title"] == "Tor Poznań"
    assert page["rows"][2]["cells"]["source"] == "wgrany"


def test_record_place_gates_name_and_save(app):
    nav, repo, recorder, _ = app
    nav.handle("OK")                                         # + Nagraj nowy tor
    rec = _base(nav)
    assert rec["kind"] == "track_record" and rec["state"] == "ready" and rec["hint"].startswith("OK start")
    nav.handle("OK")                                         # start
    _drive(recorder, oval())
    rec = _base(nav)
    assert rec["state"] == "recording" and rec["points"] > 400 and rec["map"]["car"] is not None
    nav.handle("OK")                                         # stop → the gate editor replaces this screen
    ed = _base(nav)
    assert ed["kind"] == "gate_editor" and ed["step"] == "Linia start/meta" and ed["stepSize"] == "25 m"
    for _ in range(4):
        nav.handle("Right")
    assert _base(nav)["position"].startswith("100 m z ")
    nav.handle("OK")                                         # start/finish at 100 m
    ed = _base(nav)
    assert ed["step"] == "Bramka sektora 1" and ed["gates"] == 1 and ed["position"].startswith("100 m z ")
    nav.handle("Right")
    nav.handle("Right")
    nav.handle("OK")                                         # sector gate 1 at 150 m past the line
    nav.handle("Up")                                         # step 100 m
    nav.handle("Right")
    nav.handle("Right")
    nav.handle("OK")                                         # sector gate 2 at 450 m (150 + 100 + 2×100)
    assert _base(nav)["gates"] == 3
    nav.handle("Menu")                                       # done → the name
    text = _base(nav)
    assert text["kind"] == "text" and text["text"] == "Tor 07.10"
    for _ in range(len("Tor 07.10")):
        nav.handle("text:backspace")
    for ch in "Owal":
        nav.handle(f"text:{ch}")
    nav.handle("OK")
    assert _base(nav)["title"] == "Tory"                     # back on the list, on the new track
    assert nav.snapshot()["toast"] == {"text": "Zapisano tor: Owal", "level": "ok"}
    page = _base(nav)
    assert page["rows"][page["index"]]["cells"]["name"] == "Owal"
    [info] = repo.list()
    track = repo.get(info.id)
    assert track.name == "Owal" and track.sector_count() == 3 and track.source == "recorded"
    assert track.length_m == pytest.approx(977, rel=0.03)


def test_too_short_recording(app):
    nav, _, recorder, _ = app
    nav.handle("OK")
    nav.handle("OK")
    _drive(recorder, oval()[:60])                            # ~120 m
    nav.handle("OK")
    snap = nav.snapshot()
    assert snap["overlay"]["kind"] == "message" and snap["overlay"]["title"] == "Za krótki przejazd"
    assert snap["base"]["state"] == "ready"
    nav.handle("OK")
    assert _base(nav)["kind"] == "track_record"


def test_abandon_recording_asks_first(app):
    nav, _, recorder, _ = app
    nav.handle("OK")
    nav.handle("OK")
    nav.handle("Cancel")
    assert nav.snapshot()["overlay"]["title"] == "Przerwać nagrywanie?"
    nav.handle("Left")
    nav.handle("OK")
    assert _base(nav)["title"] == "Tory" and not recorder.recording


def test_editor_cancel_steps_back_then_asks(app):
    nav, _, recorder, _ = app
    nav.handle("OK")
    nav.handle("OK")
    _drive(recorder, oval())
    nav.handle("OK")
    nav.handle("OK")                                         # start/finish
    nav.handle("OK")                                         # sector 1
    nav.handle("Cancel")
    assert _base(nav)["gates"] == 1
    nav.handle("Cancel")
    assert _base(nav)["step"] == "Linia start/meta"
    nav.handle("Cancel")
    assert nav.snapshot()["overlay"]["title"] == "Porzucić nagrany tor?"
    nav.handle("Left")
    nav.handle("OK")
    assert _base(nav)["title"] == "Tory"


def test_four_sector_gates_finish_by_themselves(app):
    nav, repo, recorder, _ = app
    nav.handle("OK")
    nav.handle("OK")
    _drive(recorder, oval())
    nav.handle("OK")
    nav.handle("OK")
    for _ in range(4):
        nav.handle("OK")                                     # each 100 m further
    assert _base(nav)["kind"] == "text"


def test_rename_conflict_then_delete(app):
    nav, repo, _, _ = app
    repo.save(_track())
    repo.save(_track("Kartodrom", "kartodrom"))
    nav.top.refresh()
    nav.top.select_key("tor-poznan")
    nav.handle("OK")
    detail = _base(nav)
    assert detail["kind"] == "track_detail" and detail["title"] == "Tor Poznań"
    assert [a["label"] for a in detail["actions"]] == ["Zmień nazwę", "Ustaw linie od nowa", "Usuń tor"]
    nav.handle("OK")                                         # Zmień nazwę
    for _ in range(len("Tor Poznań")):
        nav.handle("text:backspace")
    for ch in "kartodrom":
        nav.handle(f"text:{ch}")
    nav.handle("OK")
    assert _base(nav)["kind"] == "text" and _base(nav)["error"]
    nav.handle("text:space")
    nav.handle("text:2")
    nav.handle("OK")
    assert _base(nav)["title"] == "kartodrom 2"
    nav.handle("Up")                                         # Usuń tor
    nav.handle("OK")
    assert nav.snapshot()["overlay"]["title"] == "Usunąć tor?"
    nav.handle("Left")
    nav.handle("OK")
    assert _base(nav)["title"] == "Tory" and repo.get("tor-poznan") is None
    assert nav.snapshot()["toast"]["text"] == "Usunięto tor: kartodrom 2"


def test_place_lines_again_keeps_id_and_name(app):
    nav, repo, _, _ = app
    repo.save(_track())
    nav.top.refresh()
    nav.top.select_key("tor-poznan")
    nav.handle("OK")
    nav.handle("Down")
    nav.handle("OK")                                         # Ustaw linie od nowa
    assert _base(nav)["kind"] == "gate_editor" and _base(nav)["title"] == "Linie · Tor Poznań"
    nav.handle("OK")                                         # start/finish where it was
    nav.handle("Right")
    nav.handle("OK")                                         # one sector gate
    nav.handle("Menu")
    track = repo.get("tor-poznan")
    assert track.name == "Tor Poznań" and track.sector_count() == 2 and track.source == "imported"
    assert nav.snapshot()["toast"]["text"] == "Zapisano linie toru"
    assert _base(nav)["kind"] == "track_detail" and _base(nav)["info"][1]["value"] == "2"


def test_import_never_overwrites(app):
    nav, repo, _, source = app
    repo.save(_track())
    source.tracks = {"/media/x/tracks/poznan.json": _track()}
    nav.top.refresh()
    nav.handle("Down")
    nav.handle("OK")                                         # + Wgraj (pendrive)
    page = _base(nav)
    assert page["title"] == "Wgraj tor: pendrive" and page["rows"][0]["cells"]["name"] == "Tor Poznań"
    assert page["detail"]["lines"][0] == {"label": "plik", "value": "poznan.json"}
    nav.handle("OK")
    assert nav.snapshot()["toast"]["text"] == "Zaimportowano: Tor Poznań 2 (nazwa była zajęta)"
    assert sorted(t.name for t in repo.list()) == ["Tor Poznań", "Tor Poznań 2"]
    page = _base(nav)
    assert page["title"] == "Tory" and page["rows"][page["index"]]["cells"]["name"] == "Tor Poznań 2"


def test_import_empty_shows_the_source_status_and_rescans(app):
    nav, _, _, source = app
    source._status = "Brak pendrive’a"
    nav.handle("Down")
    nav.handle("OK")
    assert _base(nav)["empty"] == "Brak pendrive’a"
    scans = source.scans
    source.tracks = {"/media/x/tracks/poznan.json": _track()}
    source._status = ""
    nav.tick(1e9)
    assert source.scans == scans + 1 and _base(nav)["rows"][0]["cells"]["name"] == "Tor Poznań"


def test_import_file_gone(app):
    nav, _, _, source = app
    source.tracks = {"/media/x/tracks/poznan.json": _track()}
    nav.handle("Down")
    nav.handle("OK")
    source.tracks.clear()
    nav.handle("OK")
    assert nav.snapshot()["overlay"]["title"] == "Nie można wgrać toru"


def test_a_very_dense_line_is_thinned_for_the_map_keeping_its_ends():
    """A 20 000-point centre line (from another system's file) becomes a
    drawing of at most MAX_POINTS points, first and last point kept."""
    import math
    from backend.menu.screens import maps
    pts = [(600 * math.cos(2 * math.pi * i / 20000), 400 * math.sin(2 * math.pi * i / 20000)) for i in range(20001)]
    out = maps.thin(pts)
    assert 3 <= len(out) <= maps.MAX_POINTS and out[0] == pts[0] and out[-1] == pts[-1]
    assert max(math.hypot(x, y) for x, y in out) == pytest.approx(600.0, abs=1.0)
