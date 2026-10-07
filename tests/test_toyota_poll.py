"""
Tests for backend/data_sources/toyota_poll_service.py — reply parsing and decoders
on bytes recorded from the real Corolla (2026-10-03), plus the poll loop against
a fake ELM327. No hardware.
"""
import pytest

from backend.data_sources import toyota_poll_service as tps
from backend.data_sources.toyota_poll_service import FAST, SLOW, ToyotaPollService, parse_reply


def _item(req, mod=None):
    for it in FAST + SLOW:
        if it[1] == req and (mod is None or it[0] == mod):
            return it
    raise KeyError(req)


def _decode(req, data_hex, mod=None):
    return _item(req, mod)[3](list(bytes.fromhex(data_hex)))


# ── parse_reply ──────────────────────────────────────────────────────────────

def test_parse_single_frame():
    assert parse_reply("6106808071C3\r\r", "2106") == [0x80, 0x80, 0x71, 0xC3]


def test_parse_mode01_single_frame():
    assert parse_reply("41491E\r", "0149") == [0x1E]


def test_parse_multi_frame_strips_line_indices():
    resp = "00A\r0:610434CB0000B8\r1:6B6C6B000000\r\r"
    assert parse_reply(resp, "2104") == list(bytes.fromhex("34CB0000B86B6C6B000000"))


def test_parse_negative_and_nodata():
    assert parse_reply("7F2111\r", "2106") is None
    assert parse_reply("NO DATA\r", "0149") is None
    assert parse_reply("", "0149") is None


def test_parse_echo_must_sit_on_byte_boundary():
    # "6106" appears at an odd offset inside the payload of another reply
    assert parse_reply("6121061060\r", "2106") is None


# ── decoders (real bytes from obd_logs/corolla_2026-10-03) ─────────────────────

@pytest.mark.parametrize("raw, deg", [
    ("8080802D", 4.5),      # wheel straight
    ("80809356", 495.0),    # left lock
    ("80806DD6", -465.0),   # right lock
    ("808071C3", -364.5),   # left turned right after the test (confirmed by driver)
])
def test_steering_angle(raw, deg):
    assert _decode("2106", raw)["steering_angle"] == pytest.approx(deg, abs=0.05)


def test_brake_pressure_rest_and_pressed():
    rest = _decode("2104", "34CB0000B86B6C6B000000")
    assert rest == {"brake_pressure_raw": 0.0, "brake_pressure_raw_b": 0.0}
    pressed = _decode("2104", "34CB2547B86B6C6B000000")
    assert pressed == {"brake_pressure_raw": 0x47, "brake_pressure_raw_b": 0x25}


def test_g_sensors_centre_at_128():
    assert _decode("2105", "807F00") == {"accel_long": 0.0, "accel_lat": pytest.approx(-0.1)}


def test_brake_switch_is_not_polled():
    # dropped 2026-10-07: nothing used it; brake pressure carries the same information
    assert all(req != "211F" for _, req, _, _ in FAST + SLOW)


def test_mode01_hybrid_and_engine():
    assert _decode("015B", "86")["hv_battery_soc"] == pytest.approx(52.5, abs=0.1)
    assert _decode("015C", "62")["oil_temp"] == 58.0
    assert _decode("0105", "64")["coolant_temp"] == 60.0
    assert _decode("0142", "3835")["battery_voltage"] == pytest.approx(14.389)
    assert _decode("010C", "0BB8")["rpm"] == 750.0


@pytest.mark.parametrize("raw, pct", [("28", 0.0), ("AB", 100.0), ("A7", 96.9), ("10", 0.0), ("FF", 100.0)])
def test_accel_pedal_rescaled_to_0_100(raw, pct):
    assert _decode("0149", raw)["accel_pedal"] == pytest.approx(pct, abs=0.1)


def test_steering_torque_signed():
    assert _decode("210F", "FFD6")["steering_torque_raw"] == -42.0


# ── poll loop against a fake ELM ───────────────────────────────────────────────

class FakeElm:
    """Answers each command instantly from a table; records headers used."""
    REPLIES = {
        "2106": "6106808071C3", "2104": "00A\r0:610434CB2547B8\r1:6B6C6B000000",
        "211F": "611FC00000", "0149": "414928", "010D": "410D00", "010C": "410C0000",
        "2103": "610323232324", "2105": "61058A7600",
    }

    def __init__(self):
        self.out = b""
        self.header = None
        self.sent = []
        self.h1 = False

    @property
    def in_waiting(self):
        return len(self.out)

    def read(self, n):
        b, self.out = self.out[:n], self.out[n:]
        return b

    def reset_input_buffer(self):
        self.out = b""

    def write(self, data):
        cmd = data.decode().strip()
        self.sent.append(cmd)
        if cmd.startswith("ATSH"):
            self.header = cmd[4:]
        if cmd in ("ATH1", "ATH0"):
            self.h1 = cmd == "ATH1"
        if cmd == "ATZ":
            reply = "ELM327 v2.3"
        elif cmd.startswith("AT") or not cmd:
            reply = "OK"
        else:
            req = cmd[:4]
            reply = self.REPLIES.get(req, "NO DATA")
            if self.h1 and req.startswith("01") and reply != "NO DATA":
                reply = "7EA" + f"{len(reply) // 2:02X}" + reply   # ATH1: header + PCI
        self.out += (reply + "\r\r>").encode()

    def close(self):
        pass


class Bus:
    def __init__(self):
        self.msgs = {}

    def publish(self, topic, value):
        self.msgs[topic] = value


def test_poll_cycle_publishes_fast_channels():
    bus = Bus()
    svc = ToyotaPollService(bus, "/nonexistent")
    svc._ser = FakeElm()
    assert svc._init_elm()
    svc._running = True
    # run exactly one cycle
    orig = svc._next_slow
    def one_slow():
        svc._running = False
        return orig()
    svc._next_slow = one_slow
    svc._poll_loop()

    m = bus.msgs
    assert m["sensor/steering_angle"] == pytest.approx(-364.5)
    assert m["sensor/brake_pressure_raw"] == 0x47
    assert m["sensor/wheel_speed_fr"] == pytest.approx(0x23 * tps._WHEEL_SCALE)
    assert m["sensor/wheel_speed_rl"] == pytest.approx(0x24 * tps._WHEEL_SCALE)
    assert m["sensor/accel_long"] == pytest.approx(1.0)
    assert m["sensor/accel_lat"] == pytest.approx(-1.0)
    assert m["sensor/accel_pedal"] == 0.0          # raw 0x28 = pedal released
    assert m["event/obd_status"]["connected"] is True
    # the last raw reply is published for the drive store
    assert m["obd/raw"]["module"] in ("7B0", "7DF") and m["obd/raw"]["hex"]
    # every request carries its expected reply-frame count
    assert "21061" in svc._ser.sent and "21042" in svc._ser.sent
    # header switched once per module, not per request
    assert svc._ser.sent.count("ATSH7B0") == 1


def test_slow_item_skipped_after_misses_then_reprobed():
    svc = ToyotaPollService(Bus(), "/nonexistent")
    first = SLOW[0]
    svc._misses[first[1] + f"@{first[0]:03X}"] = tps._NODATA_MAX
    svc._cycle = 1
    assert svc._next_slow() is not first
    svc._slow_i = 0
    svc._cycle = tps._REPROBE_EVERY
    assert svc._next_slow() is first


def test_resolve_port_falls_back_to_any_vlinker(monkeypatch):
    monkeypatch.setattr(tps.os.path, "exists", lambda p: False)
    monkeypatch.setattr(tps.glob, "glob", lambda pat: ["/dev/serial/by-id/usb-www.vgatemall.com_vLinker_FS_X-if00-port0"])
    assert tps.resolve_port("/dev/serial/by-id/missing").endswith("vLinker_FS_X-if00-port0")
    monkeypatch.setattr(tps.glob, "glob", lambda pat: [])
    assert tps.resolve_port("/dev/serial/by-id/missing") is None


# ── fuel (meter 7C0, UDS 0x22) — bytes from the refuel 2026-10-06 ────────────

def test_parse_uds22_reply_skips_the_two_byte_did():
    assert parse_reply("62102211A0\r", "221022") == [0x11, 0xA0]
    assert parse_reply("7F2231\r", "221022") is None


def test_fuel_litres_is_averaged_and_reset_on_a_new_link():
    item = _item("221022", 0x7C0)
    item[3].reset()
    assert item[3]([0x03, 0x86])["fuel_litres"] == pytest.approx(9.02)      # tank low
    item[3].reset()                                                         # car off, refuelled
    assert item[3]([0x11, 0xA0])["fuel_litres"] == pytest.approx(45.12)
    slosh = item[3]([0x0F, 0xED])["fuel_litres"]                            # 40.77 L reading
    assert 40.77 < slosh < 45.12
    item[3].reset()


# ── several ECUs answer one functional request (2026-10-07 test drive) ────────

# How many ECUs answer each Mode-01 PID on this car (scans 2026-10-03 and -06).
RESPONDERS = {"0104": 3, "0105": 3, "0106": 1, "0107": 1, "010C": 3, "010D": 3, "010E": 1,
              "010F": 3, "0110": 1, "0111": 3, "0133": 2, "0134": 1, "0142": 3, "0144": 1,
              "0146": 3, "0149": 1, "015B": 1, "015C": 1}


def test_every_functional_request_waits_for_all_its_responders():
    for mod, req, frames, _ in FAST + SLOW:
        if mod == 0x7DF:
            assert frames == RESPONDERS[req], req


class MultiEcuElm(FakeElm):
    """Like the real ELM with functional addressing: a reply comes from each
    responding ECU; if the request said to stop after fewer, the rest arrive
    LATE — after the next command's reset_input_buffer — and look like the
    next reply."""
    REPLIES = {**FakeElm.REPLIES, "0105": "410556", "0111": "411132", "0142": "4142379E",
               "015B": "415B7D", "0146": "414637"}
    # Same PID, different value per ECU (seen on the car: ambient 34 °C engine, 15 °C hybrid).
    PER_ECU = {("0146", "7E8"): "41464A"}

    def __init__(self):
        super().__init__()
        self.late = b""
        self.turn = 0

    @property
    def in_waiting(self):
        # bytes reach the host one ELM prompt at a time: the late replies'
        # ">" comes before the new reply exists
        i = self.out.find(b">")
        return len(self.out) if i < 0 else i + 1

    def write(self, data):
        cmd = data.decode().strip()
        self.out += self.late
        self.late = b""
        req = cmd[:4]
        if cmd.startswith("01") and req in RESPONDERS:
            self.sent.append(cmd)
            want = int(cmd[4:] or 0) or RESPONDERS[req]
            n = RESPONDERS[req]
            ecus = ["7E8", "7EA", "7EE"][:n] if n > 1 else ["7EA" if req in ("0149", "015B") else "7E8"]
            self.turn += 1
            ecus = ecus[self.turn % len(ecus):] + ecus[:self.turn % len(ecus)]   # arrival order varies
            lines = []
            for ecu in ecus:
                one = self.PER_ECU.get((req, ecu)) or self.REPLIES.get(req, "NO DATA")
                lines.append(ecu + f"{len(one) // 2:02X}" + one if self.h1 else one)
            self.out += ("\r".join(lines[:want]) + "\r\r>").encode()
            if want < n:
                self.late = ("\r".join(lines[want:]) + "\r\r>").encode()
            return
        super().write(data)


def test_slow_channels_keep_coming_when_several_ecus_answer():
    bus = Bus()
    svc = ToyotaPollService(bus, "/nonexistent")
    svc._ser = MultiEcuElm()
    assert svc._init_elm()
    svc._running = True
    seen, cycles = set(), [0]
    orig = svc._next_slow
    def counted():
        cycles[0] += 1
        if cycles[0] > 3 * len(SLOW) + 2:
            svc._running = False
        return orig()
    svc._next_slow = counted
    orig_pub = bus.publish
    bus.publish = lambda t, v: (seen.add(t), orig_pub(t, v))
    svc._poll_loop()
    for key in ("coolant_temp", "throttle", "battery_voltage", "hv_battery_soc", "rpm"):
        assert f"sensor/{key}" in seen, key
    # no slow item ever read another request's reply
    assert not any(svc._misses.get(f"{r}@7DF") for r in ("0105", "0111", "0142", "015B")), svc._misses



def test_each_channel_comes_from_one_fixed_ecu():
    """Ambient answered 34 °C by the engine ECU and 15 °C by the hybrid ECU,
    in varying order — the dash must always show the hybrid's 15 °C."""
    bus = Bus()
    svc = ToyotaPollService(bus, "/nonexistent")
    svc._ser = MultiEcuElm()
    assert svc._init_elm()
    seen = []
    orig_pub = bus.publish
    bus.publish = lambda t, v: (seen.append(v) if t == "sensor/ambient_temp" else None, orig_pub(t, v))
    item = next(i for i in SLOW if i[1] == "0146")
    for _ in range(6):
        data = svc._request(item)
        assert data is not None
        svc._publish(item, data)
    assert seen == [15.0] * 6


def test_parse_mode01_with_headers_picks_the_ecu():
    resp = "7E80341464A\r7EA034146 37\r7EE03414637\r"
    assert tps.parse_mode01(resp, "0146", "7EA") == [0x37]
    assert tps.parse_mode01(resp, "0146", "7E8") == [0x4A]
    assert tps.parse_mode01(resp, "0146", None) == [0x4A]          # first that answered
    assert tps.parse_mode01("7EA03415B7D\r", "015B", "7E8") is None
    assert tps.parse_mode01("NO DATA\r", "0146", "7EA") is None
