import json

from backend.data_bus.telemetry_bus import TelemetryBus
from backend.stint.timers import RaceTimer, StintTimer


def test_stint_timer_persists_to_the_given_file(tmp_repo):
    p = tmp_repo / "state" / "timer_state.json"
    p.parent.mkdir()
    t = StintTimer(TelemetryBus(), state_file=str(p))
    t.start()
    t.pause()
    assert "stint" in json.loads(p.read_text())
    assert not (tmp_repo / "timer_state.json").exists()


def test_race_and_stint_share_the_given_file(tmp_repo):
    p = tmp_repo / "state" / "timer_state.json"
    p.parent.mkdir()
    bus = TelemetryBus()
    r, s = RaceTimer(bus, state_file=str(p)), StintTimer(bus, state_file=str(p))
    r.start(); r.pause(); s.start(); s.pause()
    assert set(json.loads(p.read_text())) == {"race", "stint"}


def test_timer_restores_from_the_given_file(tmp_repo):
    p = tmp_repo / "state" / "timer_state.json"
    p.parent.mkdir()
    bus = TelemetryBus()
    t = StintTimer(bus, state_file=str(p))
    t.start(); t.pause()
    assert StintTimer(bus, state_file=str(p)).elapsed() == t.elapsed()
