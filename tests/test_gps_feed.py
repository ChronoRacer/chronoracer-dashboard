"""
Tests for backend/timing/feed.py — the RaceBox's event/gps_sample turned
into GpsSample values (GPS time of week, week rollover, malformed payloads)
and fanned out to listeners. Plain TelemetryBus, no threads, no hardware.
"""
from dataclasses import dataclass, field

import pytest

from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.racebox_service import bus_updates
from backend.timing.feed import TOPIC, WEEK_MS, GpsFeed, GpsSampleAdapter
from backend.timing.sample import GpsSample


def _data(**overrides):
    data = {"itow_ms": 1000, "lat": 52.4170, "lon": 16.8105, "speed_kmh": 72.0,
            "heading_deg": 90.0, "fix": True, "sats": 12, "hacc_m": 0.5}
    data.update(overrides)
    return data


# ── GpsSampleAdapter ─────────────────────────────────────────────────────────

def test_adapter_turns_the_payload_into_a_sample_in_seconds():
    sample = GpsSampleAdapter().convert(_data(itow_ms=1000))
    assert sample == GpsSample(t=1.0, lat=52.4170, lon=16.8105, fix=True, speed_kmh=72.0,
                               heading_deg=90.0, sats=12, accuracy_m=0.5)


def test_adapter_keeps_samples_without_a_fix():
    sample = GpsSampleAdapter().convert(_data(fix=False, lat=0.0, lon=0.0, sats=3))
    assert sample is not None and sample.fix is False and sample.sats == 3


def test_adapter_missing_accuracy_is_none():
    data = _data()
    del data["hacc_m"]
    assert GpsSampleAdapter().convert(data).accuracy_m is None


def test_adapter_unwraps_the_gps_week_rollover():
    """iTOW restarts at 0 every Sunday midnight (GPS time); a lap across it
    must not come out a week negative."""
    adapter = GpsSampleAdapter()
    before = adapter.convert(_data(itow_ms=WEEK_MS - 40)).t
    after = adapter.convert(_data(itow_ms=0)).t
    later = adapter.convert(_data(itow_ms=40)).t
    assert after - before == pytest.approx(0.04)
    assert later - after == pytest.approx(0.04)


def test_adapter_small_step_back_is_not_a_new_week():
    adapter = GpsSampleAdapter()
    adapter.convert(_data(itow_ms=5000))
    assert adapter.convert(_data(itow_ms=4960)).t == pytest.approx(4.96)


def test_adapter_without_itow_uses_the_monotonic_clock():
    times = iter([10.0, 10.5])
    adapter = GpsSampleAdapter(clock=lambda: next(times))
    data = _data()
    del data["itow_ms"]
    assert adapter.convert(data).t == 10.0
    assert adapter.convert(_data(itow_ms=None)).t == 10.5


@pytest.mark.parametrize("bad", [
    None, "garbage", 5, [], {}, {"lat": 52.0, "lon": 16.0},
    _data(lat="n/a"), _data(lon=None), _data(lat=float("nan")), _data(lon=float("inf")),
    _data(fix="yes"), _data(fix=None), _data(itow_ms="soon"), _data(itow_ms=-40),
    _data(sats="many"), _data(speed_kmh="fast"), _data(hacc_m="good"),
    _data(lat=95.0), _data(lon=-200.0),
])
def test_adapter_rejects_malformed_payloads(bad):
    assert GpsSampleAdapter().convert(bad) is None


# ── GpsFeed ──────────────────────────────────────────────────────────────────

def _feed():
    bus = TelemetryBus()
    feed = GpsFeed(bus)
    got: list = []
    feed.add_listener(got.append)
    feed.start()
    return bus, feed, got


def test_feed_hands_bus_samples_to_listeners_and_keeps_the_last():
    bus, feed, got = _feed()
    assert feed.last is None
    bus.publish(TOPIC, _data(itow_ms=2000))
    bus.publish(TOPIC, _data(itow_ms=2040, fix=False))
    assert [s.t for s in got] == [2.0, 2.04]
    assert feed.last == got[-1] and feed.last.fix is False


def test_feed_reads_what_the_racebox_publishes():
    bus, feed, got = _feed()
    msg = dict(utc="", itow_ms=7_000_040, fix=3, sats=14, lat=52.4171, lon=16.8107,
               alt_m=80.0, speed_kmh=120.0, heading_deg=271.5, hacc_m=0.6, vacc_m=1.0,
               pdop=1.1, battery_pct=90, charging=False, g=(0, 0, 1), rot=(0, 0, 0))
    for topic, data in bus_updates(msg):
        bus.publish(topic, data)
    assert got == [GpsSample(t=7000.04, lat=52.4171, lon=16.8107, fix=True, speed_kmh=120.0,
                             heading_deg=271.5, sats=14, accuracy_m=0.6)]


def test_feed_is_silent_before_start_and_after_stop():
    bus = TelemetryBus()
    feed = GpsFeed(bus)
    got: list = []
    feed.add_listener(got.append)
    bus.publish(TOPIC, _data())
    feed.start()
    feed.stop()
    bus.publish(TOPIC, _data())
    assert got == [] and feed.last is None


def test_removed_listener_gets_nothing():
    bus, feed, got = _feed()
    other: list = []
    feed.add_listener(other.append)
    feed.remove_listener(got.append)
    feed.remove_listener(got.append)          # twice is harmless
    bus.publish(TOPIC, _data())
    assert got == [] and len(other) == 1


def test_listener_added_twice_is_called_once():
    bus, feed, got = _feed()
    feed.add_listener(got.append)
    bus.publish(TOPIC, _data())
    assert len(got) == 1


def test_a_failing_listener_does_not_stop_the_others(capsys):
    bus = TelemetryBus()
    feed = GpsFeed(bus)
    first, last = [], []

    def broken(sample):
        raise RuntimeError("boom")

    feed.add_listener(first.append)
    feed.add_listener(broken)
    feed.add_listener(last.append)
    feed.start()
    bus.publish(TOPIC, _data())
    bus.publish(TOPIC, _data(itow_ms=1040))
    assert len(first) == len(last) == 2
    out = capsys.readouterr().out
    assert out.count("boom") == 1             # logged once, not 25 times a second


def test_a_listener_may_remove_itself_while_being_called():
    bus, feed, got = _feed()
    calls = []

    def once(sample):
        calls.append(sample)
        feed.remove_listener(once)

    feed.add_listener(once)
    bus.publish(TOPIC, _data())
    bus.publish(TOPIC, _data(itow_ms=1040))
    assert len(calls) == 1 and len(got) == 2


def test_malformed_payload_reaches_no_listener():
    bus, feed, got = _feed()
    bus.publish(TOPIC, "garbage")
    bus.publish(TOPIC, _data(lat=None))
    assert got == [] and feed.last is None


def test_feed_uses_the_injected_adapter():
    bus = TelemetryBus()
    feed = GpsFeed(bus, adapter=GpsSampleAdapter(clock=lambda: 42.0))
    got: list = []
    feed.add_listener(got.append)
    feed.start()
    bus.publish(TOPIC, _data(itow_ms=None))
    assert got[0].t == 42.0


def test_an_unhashable_failing_listener_can_still_be_removed(capsys):
    @dataclass
    class Collector:                          # eq=True, so instances aren't hashable
        got: list = field(default_factory=list)

        def __call__(self, sample):
            self.got.append(sample)
            raise RuntimeError("full")

    bus = TelemetryBus()
    feed = GpsFeed(bus)
    collector = Collector()
    feed.add_listener(collector)
    feed.start()
    bus.publish(TOPIC, _data())
    feed.remove_listener(collector)
    bus.publish(TOPIC, _data(itow_ms=1040))
    assert len(collector.got) == 1
    assert "full" in capsys.readouterr().out
