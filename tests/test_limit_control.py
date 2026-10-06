# tests/test_limit_control.py
from backend.controls.controls import build_control_center
from backend.data_bus.telemetry_bus import TelemetryBus

def test_limit_parses_and_reaches_its_topic():
    bus = TelemetryBus(); got = []
    bus.subscribe("event/set_limit", lambda t, d: got.append(d))
    cc = build_control_center(bus, lambda *a, **k: None)
    assert cc.apply("limit", {"key": "coolant_temp", "warning": 100, "alarm": 110}, source="remote").ok
    assert got[-1] == {"key": "coolant_temp", "warning": 100.0, "alarm": 110.0}
    assert cc.apply("limit", {"warning": 1}, source="local").reason == "invalid"
