"""Fixes from the final review of the car-channels branch (2026-10-06)."""
import json
import pathlib
import threading

from backend.cars.profile import CarProfile, load_profile
from backend.cars.sources import start_sources
from backend.channels.registry import ChannelRegistry
from backend.controls.controls import build_control_center
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.toyota_poll_service import poll_channels

REPO = pathlib.Path(__file__).resolve().parents[1]


def _car(tmp_path, limits=None):
    lp = tmp_path / "l.json"
    if limits is not None:
        lp.write_text(limits if isinstance(limits, str) else json.dumps(limits))
    return load_profile("corolla_hev", root=str(REPO), limits_path=str(lp))


# Important 2 — a partial limit keeps the other side
def test_limit_with_one_field_keeps_the_other(tmp_path):
    bus = TelemetryBus(); got = []
    bus.subscribe("event/set_limit", lambda t, d: got.append(d))
    build_control_center(bus, lambda *a, **k: None).apply(
        "limit", {"key": "coolant_temp", "warning": 100}, source="remote")
    assert got[-1] == {"key": "coolant_temp", "warning": 100.0}
    reg = ChannelRegistry(_car(tmp_path), poll_channels())
    reg.set_limit("coolant_temp", {"warning": 100.0})
    assert (reg.threshold("coolant_temp")["warning"], reg.threshold("coolant_temp")["alarm"]) == (100.0, 113)


# Important 3 — a malformed car_limits.json never stops the dash
def test_bad_car_section_or_values_are_ignored(tmp_path):
    for bad in ({"corolla_hev": "x"}, {"corolla_hev": [1, 2]},
                {"corolla_hev": {"coolant_temp": 5, "oil_temp": {"warning": "105", "alarm": 131}}}):
        reg = ChannelRegistry(_car(tmp_path, bad), poll_channels())
        t = reg.thresholds()
        assert t["coolant_temp"]["alarm"] == 113
        assert (t["oil_temp"]["warning"], t["oil_temp"]["alarm"]) == (120, 131 if "oil_temp" in str(bad) else 130)


def test_set_limit_over_a_bad_entry_and_corrupt_file_keeps_other_cars(tmp_path):
    car = _car(tmp_path, {"corolla_hev": {"coolant_temp": 5}, "mx5_nc": {"rpm": {"alarm": 7200}}})
    car.set_limit("coolant_temp", {"warning": 100})
    assert car.limits()["coolant_temp"]["warning"] == 100
    data = json.loads((tmp_path / "l.json").read_text())
    assert data["mx5_nc"] == {"rpm": {"alarm": 7200}}
    corrupt = _car(tmp_path, "{not json")
    try:
        corrupt.set_limit("coolant_temp", {"warning": 99})
    except OSError:
        pass
    assert (tmp_path / "l.json").read_text() == "{not json"     # never overwrite what we couldn't read


# Important 1 — the settings screen gets real (null) limits, not the gauge sentinel
def test_settings_list_has_no_sentinel(qapp, tmp_repo):
    import main
    from backend.dash.chart_service import ChartDataService
    from backend.dash.driver_manager import DriverManager
    from backend.dash.overlay_manager import OverlayManager
    from backend.data_bus.state_store import StateStore
    bus = TelemetryBus()
    reg = ChannelRegistry(_car(tmp_repo), poll_channels())
    d = main.Dashboard(bus, StateStore(bus), OverlayManager(bus, reg.thresholds()), DriverManager(bus),
                       ChartDataService(bus), registry=reg)
    rpm = next(c for c in d.limitChannels() if c["key"] == "rpm")
    assert rpm["warning"] is None and rpm["alarm"] is None


# Important 4 — a skipped / second source does not publish the channel
class _Pub:
    def __init__(self, bus, keys):
        self.bus, self.keys = bus, set(keys)
    def channels(self): return self.keys
    def start(self):
        for k in self.keys:
            self.bus.publish(f"sensor/{k}", 1.0)
    def stop(self): pass


def test_skipped_and_duplicate_channels_are_not_published(monkeypatch):
    from backend.cars import sources as S
    monkeypatch.setitem(S.FACTORIES, "a", lambda bus, spec, cfg: _Pub(bus, {"coolant_temp", "rpm"}))
    monkeypatch.setitem(S.FACTORIES, "b", lambda bus, spec, cfg: _Pub(bus, {"coolant_temp", "oil_temp"}))
    bus = TelemetryBus(); seen = []
    bus.subscribe("sensor/coolant_temp", lambda t, d: seen.append("x"))
    start_sources(CarProfile("t", {"sources": [{"type": "a", "skip": ["coolant_temp"]}, {"type": "b"}]},
                             "/nonexistent"), bus, {})
    assert seen == ["x"]                                   # only source b
    seen.clear()
    start_sources(CarProfile("t", {"sources": [{"type": "a"}, {"type": "b"}]}, "/nonexistent"), bus, {})
    assert seen == ["x"]                                   # only the first owner


# Important 5 — no empty definitions before the registry is known
def test_definitions_wait_for_the_registry(tmp_path):
    from backend.mqtt.mqtt_service import MqttTelemetryService
    class Client:
        def __init__(self): self.sent = []
        def publish(self, topic, payload, qos=0): self.sent.append(payload)
    s = MqttTelemetryService.__new__(MqttTelemetryService)
    s._client, s._topic_comm, s._qos, s._car_key = Client(), "c", 1, "car"
    s._lock, s._last_defs_ts, s._connected = threading.Lock(), 0.0, True
    s._controls = type("C", (), {"describe": lambda self: []})()
    s._publish_definitions()
    assert s._client.sent == []
    s.set_registry(ChannelRegistry(_car(tmp_path), poll_channels()))
    assert json.loads(s._client.sent[-1])["sensors"]
