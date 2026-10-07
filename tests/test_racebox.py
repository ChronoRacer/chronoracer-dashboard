"""
Tests for backend/data_sources/racebox_service.py — pure-function coverage only
(decoder, framer, bus_updates). No BLE hardware or asyncio involved.
"""
import struct

import pytest

from backend.data_sources.racebox_service import (
    DATA_CLASS,
    DATA_ID,
    DATA_LEN,
    RaceBoxFramer,
    bus_updates,
    decode_data_message,
)


# ── payload / frame builders ────────────────────────────────────────────────

def _build_payload(
    *,
    itow_ms=123_456_789,
    year=2026, month=9, day=9, hh=12, mm=34, ss=56,
    fix=3, sats=11,
    lat=51.2345678, lon=20.0123456,
    alt_m=123.456,
    hacc_m=1.5, vacc_m=2.5,
    speed_kmh=108.0,
    heading_deg=12.345,
    pdop=1.50,
    battery_pct=77, charging=True,
    g=(0.25, -0.12, 0.98),
    rot=(15.0, -3.0, 0.5),
):
    """Build an 80-byte RaceBox Data Message payload from human-unit fields."""
    buf = bytearray(DATA_LEN)
    struct.pack_into('<I', buf, 0, itow_ms)
    struct.pack_into('<HBBBBB', buf, 4, year, month, day, hh, mm, ss)
    buf[20] = fix
    buf[21] = 0  # fixStatusFlags
    buf[22] = 0  # dateTimeFlags
    buf[23] = sats
    lon_raw = round(lon * 1e7)
    lat_raw = round(lat * 1e7)
    struct.pack_into('<iiii', buf, 24, lon_raw, lat_raw, 0, round(alt_m * 1000))
    struct.pack_into('<II', buf, 40, round(hacc_m * 1000), round(vacc_m * 1000))
    speed_raw = round(speed_kmh / 0.0036)
    heading_raw = round(heading_deg * 1e5)
    struct.pack_into('<ii', buf, 48, speed_raw, heading_raw)
    struct.pack_into('<H', buf, 64, round(pdop * 100))
    batt = (battery_pct & 0x7F) | (0x80 if charging else 0x00)
    buf[67] = batt
    gx, gy, gz = (round(v * 1000) for v in g)
    rx, ry, rz = (round(v * 100) for v in rot)
    struct.pack_into('<hhhhhh', buf, 68, gx, gy, gz, rx, ry, rz)
    return bytes(buf)


def _fletcher(data: bytes) -> tuple[int, int]:
    ck_a = ck_b = 0
    for byte in data:
        ck_a = (ck_a + byte) & 0xFF
        ck_b = (ck_b + ck_a) & 0xFF
    return ck_a, ck_b


def _wrap_frame(payload: bytes, cls: int = DATA_CLASS, mid: int = DATA_ID) -> bytes:
    header = bytes([cls, mid]) + struct.pack('<H', len(payload))
    ck_a, ck_b = _fletcher(header + payload)
    return b'\xb5\x62' + header + payload + bytes([ck_a, ck_b])


# ── decode_data_message ─────────────────────────────────────────────────────

def test_decode_full_fix_charging():
    payload = _build_payload()
    msg = decode_data_message(payload)

    assert msg["utc"] == "2026-09-09 12:34:56"
    assert msg["itow_ms"] == 123_456_789
    assert msg["fix"] == 3
    assert msg["sats"] == 11
    assert msg["lat"] == pytest.approx(51.2345678, abs=1e-7)
    assert msg["lon"] == pytest.approx(20.0123456, abs=1e-7)
    assert msg["alt_m"] == pytest.approx(123.456, abs=1e-3)
    assert msg["hacc_m"] == pytest.approx(1.5)
    assert msg["vacc_m"] == pytest.approx(2.5)
    assert msg["speed_kmh"] == pytest.approx(108.0)
    assert msg["heading_deg"] == pytest.approx(12.345, abs=1e-5)
    assert msg["pdop"] == pytest.approx(1.50)
    assert msg["battery_pct"] == 77
    assert msg["charging"] is True
    assert msg["g"] == pytest.approx((0.25, -0.12, 0.98))
    assert msg["rot"] == pytest.approx((15.0, -3.0, 0.5))


def test_decode_no_fix_not_charging():
    payload = _build_payload(fix=0, sats=0, battery_pct=62, charging=False)
    msg = decode_data_message(payload)

    assert msg["fix"] == 0
    assert msg["sats"] == 0
    assert msg["battery_pct"] == 62
    assert msg["charging"] is False


# ── RaceBoxFramer ────────────────────────────────────────────────────────────

def test_framer_reassembles_frame_split_across_three_chunks():
    payload = _build_payload()
    frame = _wrap_frame(payload)
    received = []
    framer = RaceBoxFramer(received.append)

    a, b, c = frame[:10], frame[10:40], frame[40:]
    framer.feed(a)
    assert received == []
    framer.feed(b)
    assert received == []
    framer.feed(c)

    assert received == [payload]


def test_framer_skips_garbage_before_frame():
    payload = _build_payload()
    frame = _wrap_frame(payload)
    garbage = bytes([0x00, 0xFF, 0x11, 0x62, 0xb5, 0x00]) * 3  # no real b5 62 sync
    received = []
    framer = RaceBoxFramer(received.append)

    framer.feed(garbage + frame)

    assert received == [payload]


def test_framer_rejects_bad_checksum_and_recovers():
    payload = _build_payload()
    good_frame = _wrap_frame(payload)
    bad_frame = bytearray(good_frame)
    bad_frame[-1] ^= 0xFF  # corrupt CK_B
    received = []
    framer = RaceBoxFramer(received.append)

    framer.feed(bytes(bad_frame))
    assert received == []  # rejected, not delivered

    # Framer must recover and decode a subsequent good frame.
    framer.feed(good_frame)
    assert received == [payload]


def test_framer_two_frames_in_one_chunk():
    payload1 = _build_payload(sats=5)
    payload2 = _build_payload(sats=9)
    chunk = _wrap_frame(payload1) + _wrap_frame(payload2)
    received = []
    framer = RaceBoxFramer(received.append)

    framer.feed(chunk)

    assert received == [payload1, payload2]


def test_framer_ignores_non_data_messages():
    """A well-formed UBX frame that isn't the 0xFF/0x01/len-80 data message
    must not be handed to on_packet."""
    other_payload = b'\x00' * 4
    frame = _wrap_frame(other_payload, cls=0x05, mid=0x00)
    received = []
    framer = RaceBoxFramer(received.append)

    framer.feed(frame)

    assert received == []


# ── bus_updates ──────────────────────────────────────────────────────────────

def _msg(**overrides):
    base = dict(
        utc="2026-09-09 12:34:56", itow_ms=1, fix=0, sats=5,
        lat=51.0, lon=20.0, alt_m=100.0,
        speed_kmh=10.0, heading_deg=90.0,
        hacc_m=1.0, vacc_m=1.0, pdop=2.5,
        battery_pct=50, charging=False,
        g=(0.0, 0.0, 0.0), rot=(0.0, 0.0, 0.0),
    )
    base.update(overrides)
    return base


def test_bus_updates_no_fix_omits_position_but_keeps_diagnostics():
    updates = dict(bus_updates(_msg(fix=0)))

    assert "sensor/gps_latitude" not in updates
    assert "sensor/gps_longitude" not in updates
    assert "sensor/gps_speed" not in updates
    assert "sensor/gps_heading" not in updates
    assert "sensor/gps_altitude" not in updates

    assert updates["sensor/gps_sats"] == 5.0
    assert updates["sensor/gps_hdop"] == 2.5
    assert updates["event/gps_fix"] == {
        "fix": False, "quality": 0, "sats": 5, "hdop": 2.5,
    }


def test_bus_updates_3d_fix_publishes_everything():
    updates = dict(bus_updates(_msg(
        fix=3, sats=11, lat=51.5, lon=20.25, alt_m=150.0,
        speed_kmh=87.3, heading_deg=45.0, pdop=1.2,
    )))

    assert updates["sensor/gps_latitude"] == 51.5
    assert updates["sensor/gps_longitude"] == 20.25
    assert updates["sensor/gps_speed"] == 87.3
    assert updates["sensor/gps_heading"] == 45.0
    assert updates["sensor/gps_altitude"] == 150.0
    assert updates["sensor/gps_sats"] == 11.0
    assert updates["sensor/gps_hdop"] == 1.2
    assert updates["event/gps_fix"] == {
        "fix": True, "quality": 2, "sats": 11, "hdop": 1.2,
    }


def test_bus_updates_2d_fix_has_position_and_quality_one():
    updates = dict(bus_updates(_msg(fix=2, sats=6)))

    assert "sensor/gps_latitude" in updates
    assert updates["event/gps_fix"]["fix"] is True
    assert updates["event/gps_fix"]["quality"] == 1

def test_bus_updates_publishes_fix_quality_as_a_sensor():
    """The pit wall only ever sees telemetry `extra`, so the 2D/3D distinction
    has to travel as a sensor channel — event/gps_fix stays car-side."""
    topics = dict(bus_updates(_msg(fix=3, sats=11)))
    assert topics["sensor/gps_fix_quality"] == 3.0
    topics = dict(bus_updates(_msg(fix=2, sats=5)))
    assert topics["sensor/gps_fix_quality"] == 2.0
    topics = dict(bus_updates(_msg(fix=0, sats=0)))
    assert topics["sensor/gps_fix_quality"] == 0.0


def test_connect_rescans_after_dropping_a_stale_link():
    """A connected RaceBox stops advertising, so a scan cannot find it. That is
    exactly the state a process that died without disconnecting leaves behind —
    the service has to drop BlueZ's leftover link and look again, or it retries
    for ever with the receiver sitting there, connected."""
    import asyncio
    from backend.data_sources.racebox_service import RaceBoxService

    svc = RaceBoxService(bus=None, address="C4:31:08:6A:C9:B8")
    scans: list[str] = []
    calls: list[str] = []

    async def fake_find():
        scans.append("scan")
        return None if len(scans) == 1 else "device-after-drop"

    async def fake_drop():
        calls.append("drop")
        return True

    svc._find_device = fake_find          # type: ignore[assignment]
    svc._drop_stale_link = fake_drop      # type: ignore[assignment]

    class _Client:
        """Records which device it was handed, then refuses to connect so the
        test stops at the point it cares about: the scan / drop / scan dance."""

        def __init__(self, device, timeout=None):
            calls.append(f"connect:{device}")

        async def connect(self):
            raise RuntimeError("no hardware in a unit test")

        async def disconnect(self):
            return None

        @property
        def is_connected(self):
            return False

    import backend.data_sources.racebox_service as mod
    real_client = getattr(mod, "BleakClient", None)
    try:
        import bleak
        bleak.BleakClient = _Client       # type: ignore[assignment]
        asyncio.run(svc._connect_and_stream())
    finally:
        if real_client is not None:
            mod.BleakClient = real_client

    assert len(scans) == 2, "it must look again once the stale link is gone"
    assert "drop" in calls
    assert "connect:device-after-drop" in calls


def test_connect_gives_up_when_there_is_no_stale_link_to_drop():
    """If nothing is holding the device it really is out of range — one scan,
    no BlueZ poking, and back to the normal backoff."""
    import asyncio
    from backend.data_sources.racebox_service import RaceBoxService

    svc = RaceBoxService(bus=None, address="C4:31:08:6A:C9:B8")
    scans: list[str] = []

    async def fake_find():
        scans.append("scan")
        return None

    async def fake_drop():
        return False

    svc._find_device = fake_find          # type: ignore[assignment]
    svc._drop_stale_link = fake_drop      # type: ignore[assignment]

    assert asyncio.run(svc._connect_and_stream()) is False
    assert len(scans) == 1


# ── event/gps_sample (lap timing / track recording feed) ────────────────────

_SAMPLE_KEYS = {"itow_ms", "lat", "lon", "speed_kmh", "heading_deg", "fix", "sats", "hacc_m"}


def test_bus_updates_gps_sample_with_fix_carries_the_whole_position():
    updates = dict(bus_updates(_msg(
        itow_ms=123_456_040, fix=3, sats=11, lat=51.5, lon=20.25,
        speed_kmh=87.3, heading_deg=45.0, hacc_m=0.8,
    )))

    assert updates["event/gps_sample"] == {
        "itow_ms": 123_456_040, "lat": 51.5, "lon": 20.25, "speed_kmh": 87.3,
        "heading_deg": 45.0, "fix": True, "sats": 11, "hacc_m": 0.8,
    }


def test_bus_updates_gps_sample_is_published_without_a_fix_too():
    """Lap timing has to see the fix drop out (it skips those positions and
    won't join points across a long hole), so the sample goes out for every
    frame, fix or not."""
    sample = dict(bus_updates(_msg(fix=0, sats=4)))["event/gps_sample"]

    assert set(sample) == _SAMPLE_KEYS
    assert sample["fix"] is False
    assert sample["sats"] == 4
    assert dict(bus_updates(_msg(fix=2, sats=6)))["event/gps_sample"]["fix"] is True


def test_bus_updates_gps_sample_types_from_a_decoded_frame():
    sample = dict(bus_updates(decode_data_message(_build_payload(fix=3))))["event/gps_sample"]

    assert set(sample) == _SAMPLE_KEYS
    assert isinstance(sample["itow_ms"], int) and isinstance(sample["sats"], int)
    assert isinstance(sample["fix"], bool)
    for key in ("lat", "lon", "speed_kmh", "heading_deg", "hacc_m"):
        assert isinstance(sample[key], float), key


def test_bus_updates_existing_topics_unchanged_by_the_sample():
    topics = [t for t, _ in bus_updates(_msg(fix=3))]
    assert topics[:-1] == [
        "sensor/gps_latitude", "sensor/gps_longitude", "sensor/gps_speed",
        "sensor/gps_heading", "sensor/gps_altitude", "sensor/gps_sats",
        "sensor/gps_hdop", "sensor/gps_fix_quality", "event/gps_fix",
    ]
    assert topics[-1] == "event/gps_sample"
