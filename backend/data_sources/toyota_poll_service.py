"""
ToyotaPollService — request/response OBD acquisition for the 2023 Toyota Corolla
2.0 hybrid (TNGA) through the vLinker FS (ELM327 v2.3).

Why polling: the Corolla's central gateway blocks the broadcast CAN on the OBD
port (ATMA shows a single ID, 0x45A), so the MX-5's passive monitor mode gets
nothing. Every value is a request to one module and its reply.

What we ask (all verified on the car 2026-10-03, see obd_logs/corolla_2026-10-03/):
  • ABS/VSC 7B0, Toyota service 0x21 (KWP local IDs — this module answers 0x22
    with NRC 0x11):
      2106 bytes 2-3  steering angle, u16, (v - 0x8000) * 0.1 deg, left = +
      2104 bytes 2,3  brake pressure, two raw channels (0 at rest, ~10-70 pressed;
                      units not calibrated yet)
      (211F byte 0 bit 7 = brake light switch — not polled since 2026-10-07)
  • EPS 7A1, service 0x21: 210F s16 = driver steering torque (raw, 0 at rest)
  • Combination meter 7C0, UDS service 0x22: 221022 u16 / 100 = fuel in the
    tank, litres (confirmed by refuelling 2026-10-06). Slow, and averaged: the
    sender reads ±5 L while the fuel sloshes.
  • Mode 01 (accel pedal 49, speed 0D, rpm 0C, HV battery 5B, engine health):
    sent FUNCTIONALLY to 7DF. Physical requests to 7E0/7E2 get NO DATA on this
    car (verified 2026-10-03); 7DF gets replies from 7E8 (engine) and 7EA
    (hybrid). The "1" suffix returns on the first reply.

Scheduling: every cycle runs the FAST list (steering, brake, pedal, speed, rpm)
plus ONE item of the SLOW list, round-robin — so slow channels never stall the
driver inputs. Requests are grouped by module so the header (ATSH) changes as
rarely as possible.

Speed: replies are read non-blocking (in_waiting + short sleep) and single-frame
requests carry the ELM "expected responses" suffix ("…1"), so the ELM returns as
soon as the reply lands instead of waiting out its timeout.
"""

import glob
import os
import threading
import time
from collections import deque
from typing import Callable, Optional

from backend.data_bus.telemetry_bus import TelemetryBus
import logging

log = logging.getLogger(__name__)

_INIT_CMDS = ["ATZ", "ATE0", "ATL0", "ATS0", "ATH0", "ATSP6", "ATCAF1", "ATAT2", "ATST19"]

_NODATA_MAX = 5           # skip a slow item after this many misses in a row …
_REPROBE_EVERY = 200      # … but retry it every N cycles
_STALE_SECS = 4.0         # no reply at all for this long → reconnect


def _u16(d, i):  return d[i] * 256 + d[i + 1]
def _s16(d, i):
    v = _u16(d, i)
    return v - 0x10000 if v & 0x8000 else v
def _trim(d):    return (d[0] - 128) * 100.0 / 128.0


# (module request id, service+id hex, reply frames, decoder(data) -> {key: value})
# data = reply bytes after the positive-response echo ("61 06" / "41 0C").
# "reply frames" is appended to the request as the ELM expected-responses digit
# so the ELM returns as soon as the last frame lands (2104 is a 2-frame ISO-TP
# reply: 125 ms without the digit, 22 ms with "2" — measured on the car).
# For Mode 01 to 7DF it is the number of ECUs that answer (engine 7E8, hybrid
# 7EA, drive motor 7EE — scans 2026-10-03/-06): asking for fewer leaves the
# other ECUs' replies to arrive late and be read as the NEXT request's reply,
# which silently dropped most slow channels on the 2026-10-07 test drive.
Item = tuple[int, str, int, Callable[[list], dict]]

# Wheel-speed bytes read ~0.79 x OBD speed (drive 2026-10-03, 0-57 km/h); scaled
# to match 010D until calibrated against GPS. Order FR, FL, RR, RL: byte0-byte1
# and byte2-byte3 grow with left steering (outer = right wheels faster).
_WHEEL_SCALE = 1.27
# G sensors in 7B0 2105: 128 = 0. Longitudinal fits 0.105 m/s^2 per bit against
# d(speed)/dt; lateral assumed the same (its fit against a steering-based proxy
# is rough). m/s^2.
_G_SCALE = 0.1

# Accel pedal (Mode 01 PID 49, "pedal position D") doesn't span 0-100 %: raw 40
# (15.7 %) at rest and ~171 (67 %) floored, seen on the car 2026-10-03. Rescale
# so the dash shows 0 % released and 100 % flat out.
_PEDAL_REST, _PEDAL_FULL = 40, 171


def _pedal_pct(raw: int) -> float:
    return max(0.0, min(100.0, (raw - _PEDAL_REST) * 100.0 / (_PEDAL_FULL - _PEDAL_REST)))


class _Averaged:
    """Decoder that publishes the mean of the last `n` readings — for a value
    that is slow in reality but noisy on the wire (fuel sloshing in the tank).
    reset() on every new link, so a refuel with the car off shows at once."""

    def __init__(self, key: str, raw: Callable[[list], float], n: int):
        self._key, self._raw = key, raw
        self._buf: deque = deque(maxlen=n)

    def __call__(self, d: list) -> dict:
        self._buf.append(self._raw(d))
        return {self._key: sum(self._buf) / len(self._buf)}

    def reset(self) -> None:
        self._buf.clear()


FAST: list[Item] = [
    (0x7B0, "2106", 1, lambda d: {"steering_angle": (_u16(d, 2) - 0x8000) * 0.1}),
    (0x7B0, "2104", 2, lambda d: {"brake_pressure_raw": float(d[3]),
                                  "brake_pressure_raw_b": float(d[2])}),
    (0x7B0, "2103", 1, lambda d: {"wheel_speed_fr": d[0] * _WHEEL_SCALE,
                                  "wheel_speed_fl": d[1] * _WHEEL_SCALE,
                                  "wheel_speed_rr": d[2] * _WHEEL_SCALE,
                                  "wheel_speed_rl": d[3] * _WHEEL_SCALE}),
    (0x7B0, "2105", 1, lambda d: {"accel_long": (d[0] - 128) * _G_SCALE,
                                  "accel_lat":  (d[1] - 128) * _G_SCALE}),
    (0x7DF, "0149", 1, lambda d: {"accel_pedal": _pedal_pct(d[0])}),
    (0x7DF, "010D", 3, lambda d: {"speed": float(d[0])}),
    (0x7DF, "010C", 3, lambda d: {"rpm": _u16(d, 0) / 4.0}),
]

SLOW: list[Item] = [
    (0x7A1, "210F", 1, lambda d: {"steering_torque_raw": float(_s16(d, 0))}),
    (0x7DF, "015B", 1, lambda d: {"hv_battery_soc": d[0] * 100.0 / 255.0}),
    (0x7DF, "0105", 3, lambda d: {"coolant_temp": d[0] - 40.0}),
    (0x7DF, "015C", 1, lambda d: {"oil_temp": d[0] - 40.0}),
    (0x7DF, "010F", 3, lambda d: {"intake_temp": d[0] - 40.0}),
    (0x7DF, "0111", 3, lambda d: {"throttle": d[0] * 100.0 / 255.0}),
    (0x7DF, "0104", 3, lambda d: {"engine_load": d[0] * 100.0 / 255.0}),
    (0x7DF, "0110", 1, lambda d: {"air_flow": _u16(d, 0) / 100.0}),
    (0x7DF, "010E", 1, lambda d: {"ignition_timing": d[0] / 2.0 - 64.0}),
    (0x7DF, "0106", 1, lambda d: {"fuel_trim_short": _trim(d)}),
    (0x7DF, "0107", 1, lambda d: {"fuel_trim_long": _trim(d)}),
    (0x7DF, "0144", 1, lambda d: {"lambda_target": _u16(d, 0) / 32768.0}),
    (0x7DF, "0134", 1, lambda d: {"lambda": _u16(d, 0) / 32768.0,
                                  "o2_current": _u16(d, 2) / 256.0 - 128.0}),
    (0x7DF, "0133", 2, lambda d: {"baro_pressure": float(d[0])}),
    (0x7DF, "0142", 3, lambda d: {"battery_voltage": _u16(d, 0) / 1000.0}),
    (0x7DF, "0146", 3, lambda d: {"ambient_temp": d[0] - 40.0}),
    # ~10 readings x ~3.3 s ≈ the last half-minute
    (0x7C0, "221022", 1, _Averaged("fuel_litres", lambda d: _u16(d, 0) / 100.0, 10)),
]



def poll_channels() -> set:
    """Every bus key FAST + SLOW can publish (decoders run on a dummy reply;
    averaging decoders are reset afterwards)."""
    keys = set()
    for _, _, _, dec in FAST + SLOW:
        keys |= set(dec([0] * 32).keys())
        if hasattr(dec, "reset"):
            dec.reset()
    return keys

def resolve_port(preferred: str) -> Optional[str]:
    """The configured adapter if present, else any vLinker on USB (the Corolla's
    adapter has a different serial than the MX-5's)."""
    if preferred and os.path.exists(preferred):
        return preferred
    found = sorted(glob.glob("/dev/serial/by-id/*vLinker*"))
    return found[0] if found else None


def set_low_latency(ser) -> bool:
    """Ask the USB-serial driver to hand bytes over at once. The vLinker's FTDI
    chip otherwise buffers up to its 16 ms latency timer before passing a reply
    to the host — ~16 ms per request was exactly what we measured, i.e. the
    chip, not the car, set the poll rate. ftdi_sio maps ASYNC_LOW_LATENCY to a
    1 ms timer."""
    try:
        ser.set_low_latency_mode(True)
        return True
    except Exception as e:                 # not FTDI / not permitted
        log.info(f"[ToyotaPoll] low-latency mode unavailable: {e}")
        return False


def parse_reply(resp: str, req: str) -> Optional[list]:
    """ELM reply (ATS0/ATH0/CAF1) → data bytes after the positive echo, or None.

    Single frame: "6106808071C3".  Multi-frame: "00A\\r0:61043\\r1:…" — line
    indices "N:" are stripped and the lines joined before searching.
    """
    hexchars = set("0123456789ABCDEF")
    body = ""
    for ln in resp.upper().replace("\n", "\r").split("\r"):
        ln = ln.strip().replace(" ", "")
        if len(ln) > 2 and ln[1] == ":":
            ln = ln[2:]
        if ln and set(ln) <= hexchars and len(ln) > 3:
            body += ln
    echo = f"{int(req[0:2], 16) + 0x40:02X}{req[2:].upper()}"   # 21/01: 1-byte id, 22: 2-byte DID
    i = body.find(echo)
    while i >= 0 and i % 2:            # must sit on a byte boundary
        i = body.find(echo, i + 1)
    if i < 0:
        return None
    payload = body[i + len(echo):]
    return [int(payload[j:j + 2], 16) for j in range(0, len(payload) - 1, 2)]


# Mode 01 PIDs that several ECUs answer: whose reply counts. They mostly agree,
# but not always — ambient read 34 °C from the engine ECU and 15 °C (true) from
# the hybrid ECU, and the dash jumped between them depending on who answered
# first (2026-10-07). Single-responder PIDs need no entry.
ECU_FOR = {
    "0104": "7E8", "0105": "7E8", "010C": "7E8", "010D": "7E8", "010F": "7E8",
    "0111": "7E8", "0133": "7E8", "0142": "7E8",
    "0146": "7EA",
}


def parse_mode01(resp: str, req: str, ecu: Optional[str]) -> Optional[list]:
    """Mode-01 reply with headers on (ATH1, ATS0, CAF1): one line per ECU,
    "7EA" + PCI length + data, e.g. "7EA03414637". → data bytes after the
    echo from `ecu` (None: the first ECU that answered), or None."""
    echo = f"{int(req[0:2], 16) + 0x40:02X}{req[2:].upper()}"
    hexchars = set("0123456789ABCDEF")
    for ln in resp.upper().replace("\n", "\r").split("\r"):
        ln = ln.strip().replace(" ", "")
        if len(ln) < 5 + len(echo) or not set(ln) <= hexchars:
            continue
        hdr, n = ln[:3], int(ln[3:5], 16)
        data = ln[5:5 + 2 * n]
        if data.startswith(echo) and (ecu is None or hdr == ecu):
            payload = data[len(echo):]
            return [int(payload[j:j + 2], 16) for j in range(0, len(payload) - 1, 2)]
    return None


class ToyotaPollService:
    def __init__(self, bus: TelemetryBus, port: str, baudrate: int = 115200):
        self._bus = bus
        self._port_pref = port
        self._port: Optional[str] = None
        self._baudrate = baudrate
        self._running = False
        self._connected = None
        self._ser = None
        self._thread: Optional[threading.Thread] = None
        self._header: Optional[int] = None
        self._h1 = False
        self._misses: dict[str, int] = {}
        self._cycle = 0
        self._slow_i = 0
        self.rate_hz = 0.0              # fast-cycle rate, for diagnostics

    def channels(self) -> set:
        return poll_channels()

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(target=self._run, name="ToyotaPoll", daemon=True)
        self._thread.start()
        log.info(f"[ToyotaPoll] started (prefer {self._port_pref})")

    def stop(self) -> None:
        self._running = False
        t = self._thread
        if t is not None and t.is_alive():
            t.join(timeout=2.0)
        self._set_connected(False)

    # ── main loop ────────────────────────────────────────────────────────────
    def _run(self) -> None:
        import serial
        while self._running:
            try:
                self._port = resolve_port(self._port_pref)
                if not self._port:
                    raise RuntimeError("no vLinker on USB")
                self._ser = serial.Serial(self._port, self._baudrate, timeout=0)
                set_low_latency(self._ser)
                if not self._init_elm():
                    raise RuntimeError("ELM init failed")
                self._poll_loop()
            except Exception as e:
                msg = str(e)
                if self._running and msg != getattr(self, "_last_err", None):   # once per new problem
                    log.warning(f"[ToyotaPoll] {msg} — retrying every 5 s")
                    self._last_err = msg
            finally:
                self._set_connected(False)
                try:
                    if self._ser:
                        self._ser.close()
                except Exception:
                    pass
                self._ser = None
            if self._running:
                time.sleep(5.0)

    def _send(self, cmd: str, timeout: float = 0.5) -> str:
        ser = self._ser
        ser.reset_input_buffer()
        ser.write((cmd + "\r").encode())
        deadline = time.monotonic() + timeout
        buf = b""
        while time.monotonic() < deadline:
            n = ser.in_waiting
            if n:
                buf += ser.read(n)
                if buf.endswith(b">"):
                    break
            else:
                time.sleep(0.001)
        return buf.decode(errors="replace").replace(">", "")

    def _init_elm(self) -> bool:
        self._ser.write(b"\r")          # break any monitor mode left running
        time.sleep(0.3)
        self._ser.reset_input_buffer()
        for cmd in _INIT_CMDS:
            resp = self._send(cmd, 2.5 if cmd == "ATZ" else 1.0).upper()
            if cmd == "ATZ" and "ELM327" not in resp:
                log.info(f"[ToyotaPoll] ATZ unexpected: {resp!r}")
                return False
        self._header = None
        self._h1 = False                 # _INIT_CMDS set ATH0
        for item in FAST + SLOW:
            reset = getattr(item[3], "reset", None)
            if reset:
                reset()
        return True

    def _request(self, item: Item) -> Optional[list]:
        mod, req, frames, _ = item
        if mod != self._header:
            self._send(f"ATSH{mod:03X}")
            # Headers on only for functional requests: they tell which ECU
            # answered (ECU_FOR); module requests stay headerless.
            want_h1 = mod == 0x7DF
            if want_h1 != self._h1:
                self._send("ATH1" if want_h1 else "ATH0")
                self._h1 = want_h1
            self._header = mod
        resp = self._send(f"{req}{frames}")
        data = (parse_mode01(resp, req, ECU_FOR.get(req)) if self._h1
                else parse_reply(resp, req))
        if data is not None:
            # raw bytes for the drive store, so calibrations can be re-applied later
            self._bus.publish("obd/raw", {"module": f"{mod:03X}", "request": req,
                                          "hex": bytes(data).hex().upper()})
        return data

    def _publish(self, item: Item, data: list) -> bool:
        try:
            for key, val in item[3](data).items():
                self._bus.publish(f"sensor/{key}", float(val))
            return True
        except (IndexError, ValueError, TypeError):
            return False

    def _poll_loop(self) -> None:
        last_ok = time.monotonic()
        t_rate, n_rate = time.monotonic(), 0
        while self._running:
            got = False
            slow = self._next_slow()
            # A slow item for the first FAST module goes in front (its header is
            # set anyway); anything else goes last, after the FAST tail module.
            cycle = FAST + [slow] if slow is not None else list(FAST)
            if slow is not None and slow[0] == FAST[0][0]:
                cycle = [slow] + list(FAST)
            for item in cycle:
                data = self._request(item)
                ok = data is not None and self._publish(item, data)
                got = got or ok
                if item is slow:
                    k = item[1] + f"@{item[0]:03X}"
                    self._misses[k] = 0 if ok else self._misses.get(k, 0) + 1
            self._cycle += 1

            now = time.monotonic()
            if got:
                last_ok = now
                self._last_err = None
                self._set_connected(True)
            elif now - last_ok > _STALE_SECS:
                log.info("[ToyotaPoll] no replies — re-initialising link")
                return
            n_rate += 1
            if now - t_rate >= 60.0:
                self.rate_hz = n_rate / (now - t_rate)
                log.info(f"[ToyotaPoll] fast cycle {self.rate_hz:.1f} Hz")
                t_rate, n_rate = now, 0

    def _next_slow(self) -> Optional[Item]:
        reprobe = self._cycle % _REPROBE_EVERY == 0
        for _ in range(len(SLOW)):
            item = SLOW[self._slow_i]
            self._slow_i = (self._slow_i + 1) % len(SLOW)
            if reprobe or self._misses.get(item[1] + f"@{item[0]:03X}", 0) < _NODATA_MAX:
                return item
        return None

    def _set_connected(self, ok: bool) -> None:
        if ok == self._connected:
            return
        self._connected = ok
        self._bus.publish("event/obd_status", {
            "connected": ok,
            "state":     "connected" if ok else "disconnected",
            "via":       "elm-poll-toyota",
            "port":      self._port,
            "ts":        time.time(),
        })
        log.warning(f"[ToyotaPoll] {'connected' if ok else 'disconnected'}")
