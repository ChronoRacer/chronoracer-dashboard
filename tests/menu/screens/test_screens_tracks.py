"""
Tory, end to end through the Navigator: record a lap, place the start/finish
and sector gates with the arrows, name it, save; rename, place the lines
again, delete.
Real SQLite repository and TrackRecorder; synthetic GPS.
"""
import math

import pytest

from backend.menu.screens.factory import AppDeps, AppScreens
from backend.menu.navigator import Navigator
from backend.gps.sample import GpsSample
from backend.tracks import geo
from backend.tracks.model import Gate, Track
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


class TrackSessions:
    """TrackSessions fake: how many sessions each track id has, and renames."""

    def __init__(self, counts=None):
        self.counts = dict(counts or {})
        self.renamed = []
        self.error = None

    def count_on_track(self, track_id):
        return self.counts.get(track_id, 0)

    def track_ids(self):
        return {tid for tid, n in self.counts.items() if n}

    def rename_track(self, track_id, name):
        if self.error is not None:
            raise self.error
        self.renamed.append((track_id, name))
        return self.counts.get(track_id, 0)


def _track(name="Tor Poznań", tid="tor-poznan", source="recorded"):
    a, b = geo.gate_across((0.0, 0.0), (1.0, 0.0), 30.0)
    return Track(tid, name, Gate(PROJ.to_latlon(a), PROJ.to_latlon(b)),
                 centerline=tuple(oval(5.0)), length_m=977.0, source=source)


@pytest.fixture
def app(tmp_path):
    repo = SqliteTrackRepository(str(tmp_path / "tracks.db"))
    recorder = TrackRecorder()
    deps = AppDeps("corolla_hev", "Toyota", None, Status(), None, repo, None, None, None,
                   recorder=recorder, gate_length_m=30.0, track_sessions=TrackSessions(),
                   clock=lambda: 1791380700.0)
    screens = AppScreens(deps)
    nav = Navigator(screens.home())
    nav.push(screens.tracks())
    nav.track_sessions = deps.track_sessions
    return nav, repo, recorder


def _base(nav):
    return nav.snapshot()["base"]


def _drive(recorder, points, t0=0.0):
    for i, (lat, lon) in enumerate(points):
        recorder.on_sample(GpsSample(t0 + i * 0.1, lat, lon, True, sats=12))


def test_list_has_the_record_action_then_tracks(app):
    nav, repo, _ = app
    repo.save(_track())
    nav.top.refresh()
    rows = _base(nav)["rows"]
    assert [r["cells"]["name"] for r in rows] == ["+ Nagraj nowy tor", "Tor Poznań"]
    assert [r["tag"] for r in rows] == ["action", ""]
    nav.handle("Up")                                         # wraps to the track
    page = _base(nav)
    assert page["preview"]["gates"][0]["label"] == "S/M" and page["detail"]["title"] == "Tor Poznań"
    assert page["rows"][1]["cells"]["source"] == "nagrany"


def test_record_place_gates_name_and_save(app):
    nav, repo, recorder = app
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
    nav, _, recorder = app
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
    nav, _, recorder = app
    nav.handle("OK")
    nav.handle("OK")
    nav.handle("Cancel")
    assert nav.snapshot()["overlay"]["title"] == "Przerwać nagrywanie?"
    nav.handle("Left")
    nav.handle("OK")
    assert _base(nav)["title"] == "Tory" and not recorder.recording


def test_editor_cancel_steps_back_then_asks(app):
    nav, _, recorder = app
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
    nav, repo, recorder = app
    nav.handle("OK")
    nav.handle("OK")
    _drive(recorder, oval())
    nav.handle("OK")
    nav.handle("OK")
    for _ in range(4):
        nav.handle("OK")                                     # each 100 m further
    assert _base(nav)["kind"] == "text"


def test_rename_conflict_then_delete(app):
    nav, repo, _ = app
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


def test_place_lines_again_keeps_id_name_and_origin(app):
    nav, repo, _ = app
    repo.save(_track(source="migrated"))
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
    assert track.name == "Tor Poznań" and track.sector_count() == 2 and track.source == "migrated"
    assert nav.snapshot()["toast"]["text"] == "Zapisano linie toru"
    assert _base(nav)["kind"] == "track_detail" and _base(nav)["info"][1]["value"] == "2"


def test_a_very_dense_line_is_thinned_for_the_map_keeping_its_ends():
    """A 20 000-point line becomes a drawing of at most MAX_POINTS points,
    first and last point kept."""
    import math
    from backend.menu.screens import maps
    pts = [(600 * math.cos(2 * math.pi * i / 20000), 400 * math.sin(2 * math.pi * i / 20000)) for i in range(20001)]
    out = maps.thin(pts)
    assert 3 <= len(out) <= maps.MAX_POINTS and out[0] == pts[0] and out[-1] == pts[-1]
    assert max(math.hypot(x, y) for x, y in out) == pytest.approx(600.0, abs=1.0)


def _open_track(nav, track_id):
    nav.top.refresh()
    nav.top.select_key(track_id)
    nav.handle("OK")


def _actions(nav):
    return [(a["label"], a["enabled"]) for a in _base(nav)["actions"]]


def test_a_track_says_how_many_sessions_were_raced_on_it(app):
    nav, repo, _ = app
    nav.track_sessions.counts["tor-poznan"] = 2
    repo.save(_track())
    repo.save(_track("Kartodrom", "kartodrom"))
    nav.top.refresh()
    nav.top.select_key("tor-poznan")
    assert _base(nav)["detail"]["lines"][-1] == {"label": "Sesje", "value": "2"}
    nav.handle("OK")
    assert _base(nav)["info"][-1] == {"label": "Sesje", "value": "2"}
    nav.handle("Cancel")
    nav.top.select_key("kartodrom")
    assert _base(nav)["detail"]["lines"][-1] == {"label": "Sesje", "value": "brak"}


def test_lines_cannot_be_placed_again_on_a_track_with_sessions(app):
    """Its sessions' sector times were measured with these gates."""
    nav, repo, _ = app
    nav.track_sessions.counts["tor-poznan"] = 1
    repo.save(_track())
    _open_track(nav, "tor-poznan")
    assert _actions(nav) == [("Zmień nazwę", True), ("Ustaw linie od nowa", False), ("Usuń tor", True)]
    nav.handle("Down")
    nav.handle("OK")
    assert _base(nav)["kind"] == "track_detail"
    nav.track_sessions.counts["tor-poznan"] = 0               # its last session deleted in Sesje
    nav.handle("Cancel")
    _open_track(nav, "tor-poznan")
    assert _actions(nav)[1] == ("Ustaw linie od nowa", True)


def test_deleting_a_track_with_sessions_says_they_stay(app):
    nav, repo, _ = app
    nav.track_sessions.counts["tor-poznan"] = 2
    repo.save(_track())
    _open_track(nav, "tor-poznan")
    nav.handle("Up")                                         # Usuń tor
    nav.handle("OK")
    over = nav.snapshot()["overlay"]
    assert over["title"] == "Na pewno usunąć tor?"
    assert over["message"] == ("Na torze „Tor Poznań” są 2 sesje. Zostaną w Sesjach z jego nazwą, "
                               "ale toru nie będzie już można wybrać do wyścigu.")
    nav.handle("OK")                                         # "Nie" is preselected
    assert repo.get("tor-poznan") is not None
    nav.handle("OK")
    nav.handle("Left")
    nav.handle("OK")
    assert repo.get("tor-poznan") is None


@pytest.mark.parametrize("count, words", [
    (1, "Na torze „Tor Poznań” jest 1 sesja. Zostanie w Sesjach"),
    (5, "Na torze „Tor Poznań” jest 5 sesji. Zostaną w Sesjach"),
    (12, "Na torze „Tor Poznań” jest 12 sesji. Zostaną w Sesjach"),
    (22, "Na torze „Tor Poznań” są 22 sesje. Zostaną w Sesjach")])
def test_the_question_counts_the_sessions_in_polish(app, count, words):
    nav, repo, _ = app
    nav.track_sessions.counts["tor-poznan"] = count
    repo.save(_track())
    _open_track(nav, "tor-poznan")
    nav.handle("Up")
    nav.handle("OK")
    assert nav.snapshot()["overlay"]["message"].startswith(words)


def test_deleting_a_track_without_sessions_asks_the_plain_question(app):
    nav, repo, _ = app
    repo.save(_track())
    _open_track(nav, "tor-poznan")
    nav.handle("Up")
    nav.handle("OK")
    over = nav.snapshot()["overlay"]
    assert (over["title"], over["message"]) == ("Usunąć tor?", "„Tor Poznań” zostanie usunięty z auta.")


def _rename(nav, old, new):
    nav.handle("OK")                                         # Zmień nazwę
    for _ in range(len(old)):
        nav.handle("text:backspace")
    for ch in new:
        nav.handle("text:space" if ch == " " else f"text:{ch}")
    nav.handle("OK")


def test_renaming_a_track_renames_it_in_its_sessions(app):
    nav, repo, _ = app
    nav.track_sessions.counts["tor-poznan"] = 2
    repo.save(_track())
    _open_track(nav, "tor-poznan")
    _rename(nav, "Tor Poznań", "Poznan")
    assert repo.get("tor-poznan").name == "Poznan"
    assert nav.track_sessions.renamed == [("tor-poznan", "Poznan")]
    assert nav.snapshot()["toast"] == {"text": "Zmieniono nazwę: Poznan", "level": "ok"}


def test_a_name_refused_for_the_track_renames_no_session(app):
    nav, repo, _ = app
    repo.save(_track())
    repo.save(_track("Kartodrom", "kartodrom"))
    _open_track(nav, "tor-poznan")
    _rename(nav, "Tor Poznań", "kartodrom")
    assert _base(nav)["kind"] == "text" and nav.track_sessions.renamed == []


def test_sessions_that_cannot_be_renamed_are_reported(app):
    nav, repo, _ = app
    nav.track_sessions.error = OSError(30, "Read-only file system")
    repo.save(_track())
    _open_track(nav, "tor-poznan")
    _rename(nav, "Tor Poznań", "Poznan")
    assert repo.get("tor-poznan").name == "Poznan" and _base(nav)["kind"] == "track_detail"
    assert nav.snapshot()["toast"] == {"text": "Zmieniono nazwę toru, ale nie w jego sesjach", "level": "error"}


def test_a_new_track_never_takes_the_id_of_a_deleted_track_with_sessions(app):
    nav, repo, recorder = app
    nav.track_sessions.counts["owal"] = 2                    # sessions of a deleted "Owal"
    nav.handle("OK")                                         # + Nagraj nowy tor
    nav.handle("OK")
    _drive(recorder, oval())
    nav.handle("OK")
    nav.handle("OK")                                         # start/finish
    nav.handle("Menu")                                       # done, no sector gates
    for _ in range(len("Tor 07.10")):
        nav.handle("text:backspace")
    for ch in "Owal":
        nav.handle(f"text:{ch}")
    nav.handle("OK")
    [info] = repo.list()
    assert (info.id, info.name) == ("owal-2", "Owal")
