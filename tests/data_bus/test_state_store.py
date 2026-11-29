"""StateStore stamps readings with a monotonic clock: a Pi has no RTC, so the
wall clock jumps when NTP or the GPS sets it after boot, and freshness
("—" after 30 s without a reading) must not jump with it."""
import time

from backend.data_bus.state_store import StateStore
from backend.data_bus.telemetry_bus import TelemetryBus


def test_staleness_survives_wall_clock_jump():
    bus = TelemetryBus()
    fake = [1000.0]
    store = StateStore(bus, clock=lambda: fake[0])
    bus.publish("sensor/rpm", 1500.0)
    fake[0] += 5.0
    bus.publish("sensor/speed", 42.0)
    stamps = store.get_sensor_timestamps()
    assert stamps == {"rpm": 1000.0, "speed": 1005.0}


def test_default_clock_is_monotonic_not_wall_time():
    bus = TelemetryBus()
    store = StateStore(bus)
    before = time.monotonic()
    bus.publish("sensor/rpm", 1500.0)
    after = time.monotonic()
    assert before <= store.get_sensor_timestamps()["rpm"] <= after
