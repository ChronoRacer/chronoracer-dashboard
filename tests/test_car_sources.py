# tests/test_car_sources.py
import pathlib
from backend.cars.profile import CarProfile
from backend.cars.sources import start_sources
from backend.data_bus.telemetry_bus import TelemetryBus

class Fake:
    def __init__(self, keys): self.keys, self.started = set(keys), False
    def channels(self): return self.keys
    def start(self): self.started = True
    def stop(self): pass

def _profile(sources):
    return CarProfile("t", {"sources": sources}, "/nonexistent/limits.json")

def test_profile_sources_start_and_union(monkeypatch):
    from backend.cars import sources as S
    monkeypatch.setitem(S.FACTORIES, "a", lambda bus, spec, cfg: Fake({"rpm", "speed"}))
    monkeypatch.setitem(S.FACTORIES, "b", lambda bus, spec, cfg: Fake({"gps_speed"}))
    st = start_sources(_profile([{"type": "a"}, {"type": "b"}]), TelemetryBus(), {})
    assert st.available == {"rpm", "speed", "gps_speed"} and all(s.started for s in st.services.values())
    assert st.owner["rpm"] == "a"

def test_unknown_type_is_logged_and_skipped(capsys):
    st = start_sources(_profile([{"type": "mx5_can_sniff"}]), TelemetryBus(), {})
    assert st.available == set() and "mx5_can_sniff" in capsys.readouterr().out

def test_skip_and_conflict(monkeypatch, capsys):
    from backend.cars import sources as S
    monkeypatch.setitem(S.FACTORIES, "a", lambda bus, spec, cfg: Fake({"coolant_temp", "rpm"}))
    monkeypatch.setitem(S.FACTORIES, "b", lambda bus, spec, cfg: Fake({"coolant_temp"}))
    st = start_sources(_profile([{"type": "a", "skip": ["coolant_temp"]}, {"type": "b"}]), TelemetryBus(), {})
    assert st.owner["coolant_temp"] == "b"
    st2 = start_sources(_profile([{"type": "a"}, {"type": "b"}]), TelemetryBus(), {})
    assert st2.owner["coolant_temp"] == "a" and "coolant_temp" in capsys.readouterr().out

def test_switches_still_disable_sources(monkeypatch):
    from backend.cars import sources as S
    monkeypatch.setitem(S.FACTORIES, "racebox", lambda bus, spec, cfg: Fake({"gps_speed"}))
    st = start_sources(_profile([{"type": "racebox"}]), TelemetryBus(), {"RACEBOX_ENABLED": False})
    assert st.available == set()

def test_sim_source_starts_from_profile():
    st = start_sources(_profile([{"type": "sim"}]), TelemetryBus(), {"SIM_SENSOR_HZ": 6, "SIM_GPS_HZ": 25})
    try:
        assert st.owner["speed"] == "sim" and st.owner["gps_latitude"] == "sim" and len(st.available) == 60
    finally:
        st.stop()
