"""
CanObdService — passive sniffer of the Mazda MX-5 NC's broadcast CAN (the OBD-II
port HS-CAN, pins 6/14). Reads the NC's native high-rate frames and publishes
them on the TelemetryBus — far faster/lower-latency than ELM327 PID polling
(50-100 Hz vs ~5 Hz), and adds chassis signals OBD generic PIDs don't expose
(brake pressure, steering, wheel speeds).

It is the planned upgrade over OBDService (ELM327); the ELM327 path stays as the
diagnostics/DTC channel. Disabled by default — set config.OBD_CAN_ENABLED=True
once a CAN interface is wired to the OBD port and the IDs below are confirmed.

⚠️ THE CAN IDs / BYTE OFFSETS / FORMULAS BELOW ARE COMMUNITY REVERSE-ENGINEERED
   (RaceChronoDiyBleDevice can_db/mazda_mx5_nc). VERIFY ON THE ACTUAL CAR WITH
   `candump` BEFORE TRUSTING — especially 0x085 brake pressure (DSC-only) and the
   steering/wheel scaling. They are isolated in _DECODERS so they're easy to fix.

Bus topics published (sensor/<key>):
  obd_rpm, obd_vehicle_speed, obd_accel_pos          (0x201)
  obd_coolant_temp, obd_throttle_pos, obd_intake_temp (0x240)
  brake_pressure, brake_switch                        (0x085)
  steering_angle                                      (0x081)
  clutch_switch                                       (0x231)
  wheel_speed_fl/fr/rl/rr                             (0x4B0)
Also emits event/obd_status {connected, state:"connected", via:"can", ...} once
frames start flowing.
"""

import struct
import threading
import time
from typing import Optional

from services.telemetry_bus import TelemetryBus

try:
    import can  # python-can
    _CAN_AVAILABLE = True
except ImportError:
    _CAN_AVAILABLE = False


# ── NC broadcast-CAN decoders (VERIFY ON CAR) ─────────────────────────────────
def _u16(d, i):  return struct.unpack_from(">H", d, i)[0]
def _s16(d, i):  return struct.unpack_from(">h", d, i)[0]
def _s8(d, i):   return struct.unpack_from(">b", d, i)[0]


def _decode_0x201(d: bytes) -> dict:
    # Engine RPM (0-1), Vehicle speed (4-5), Accelerator (6)
    if len(d) < 7:
        return {}
    return {
        "obd_rpm":           _u16(d, 0) / 4.0,
        "obd_vehicle_speed": (_s16(d, 4) / 100.0) - 100.0,   # m/s*3.6 → km/h
        # Accelerator %: read UNSIGNED (pedal is 0-100%, never negative — the old
        # signed _s8 flipped any raw >=128 to a large negative) and clamp. Scaling
        # still TBC on car like the rest of this reverse-engineered group.
        "obd_accel_pos":     max(0.0, min(100.0, d[6] * 2.0)),
    }


def _decode_0x240(d: bytes) -> dict:
    # Coolant (1), Throttle (3), Intake air temp (4)
    if len(d) < 5:
        return {}
    return {
        "obd_coolant_temp": d[1] - 40.0,
        "obd_throttle_pos": 100.0 * d[3] / 255.0,
        "obd_intake_temp":  d[4] - 40.0,
    }


def _decode_0x085(d: bytes) -> dict:
    # Brake pressure (0-1, kPa), brake switch (byte2 bit1). DSC-equipped cars.
    if len(d) < 3:
        return {}
    return {
        "brake_pressure": (3.4518689053 * _u16(d, 0) - 327.27) / 1000.0,
        "brake_switch":   float((d[2] >> 1) & 0x1),
    }


def _decode_0x081(d: bytes) -> dict:
    # Steering angle (2-3, signed; right = +). Scaling = raw counts (TBC).
    if len(d) < 4:
        return {}
    return {"steering_angle": float(_s16(d, 2))}


def _decode_0x231(d: bytes) -> dict:
    # Clutch switch (byte1 bit7)
    if len(d) < 2:
        return {}
    return {"clutch_switch": float((d[1] >> 7) & 0x1)}


def _decode_0x4B0(d: bytes) -> dict:
    # Wheel speeds FL/FR/RL/RR (each signed 16, m/s*3.6 → km/h)
    if len(d) < 8:
        return {}
    return {
        "wheel_speed_fl": (_s16(d, 0) / 100.0) - 100.0,
        "wheel_speed_fr": (_s16(d, 2) / 100.0) - 100.0,
        "wheel_speed_rl": (_s16(d, 4) / 100.0) - 100.0,
        "wheel_speed_rr": (_s16(d, 6) / 100.0) - 100.0,
    }


_DECODERS = {
    0x201: _decode_0x201,
    0x240: _decode_0x240,
    0x085: _decode_0x085,
    0x081: _decode_0x081,
    0x231: _decode_0x231,
    0x4B0: _decode_0x4B0,
}


class CanObdService:
    def __init__(
        self,
        bus: TelemetryBus,
        interface: str = "can1",
        bitrate: int = 500000,
    ):
        self._bus       = bus
        self._interface = interface
        self._bitrate   = bitrate
        self._running   = False
        self._thread: Optional[threading.Thread] = None
        self._connected = False

    def start(self) -> None:
        if not _CAN_AVAILABLE:
            print("[CanObdService] python-can not installed — not starting")
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, name="CanObdService", daemon=True)
        self._thread.start()
        print(f"[CanObdService] started on {self._interface} (NC OBD-port CAN)")

    def stop(self) -> None:
        self._running = False
        if self._connected:
            self._bus.publish("event/obd_status",
                              {"connected": False, "state": "disconnected",
                               "via": "can", "ts": time.time()})

    def _run(self) -> None:
        while self._running:
            try:
                self._connect_and_read()
            except Exception as e:
                print(f"[CanObdService] error: {e} — retry in 5s")
                self._set_connected(False)
                time.sleep(5)

    def _connect_and_read(self) -> None:
        bus = can.interface.Bus(channel=self._interface, interface="socketcan")  # type: ignore
        try:
            while self._running:
                msg = bus.recv(timeout=1.0)
                if msg is None:
                    continue
                dec = _DECODERS.get(msg.arbitration_id)
                if dec is None:
                    continue
                if not self._connected:
                    self._set_connected(True)
                for key, val in dec(bytes(msg.data)).items():
                    self._bus.publish(f"sensor/{key}", float(val))
        finally:
            try:
                bus.shutdown()
            except Exception:
                pass

    def _set_connected(self, ok: bool) -> None:
        if ok == self._connected:
            return
        self._connected = ok
        self._bus.publish("event/obd_status", {
            "connected": ok,
            "state":     "connected" if ok else "disconnected",
            "via":       "can",
            "interface": self._interface,
            "ts":        time.time(),
        })
