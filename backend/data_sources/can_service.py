"""
CANService — reads CAN frames via python-can (socketcan) and publishes decoded
sensor values to TelemetryBus.

Frame layout (from hardware spec):
  0x100 → [int16/10 cabin_temperature, uint16/10 cabin_humidity,
            int16/10 bay_temperature,   uint16/10 bay_humidity]
  0x101 → [uint16/100 afr]
  0x110 → [int16/10 trunk_temperature, uint16/10 trunk_humidity]
  0x111 → [int16/10 gearbox_temperature, int16/10 diff_temperature]
  0x112 → [uint16/10 fuel_level]
  0x1F0 → heartbeat
  0x1FF → time sync / config (sent at startup)

Reconnects automatically on CanError.
"""
import struct
import os
import threading
import time
from typing import Optional

from backend.data_bus.telemetry_bus import TelemetryBus
import logging

log = logging.getLogger(__name__)

try:
    import can
    _CAN_AVAILABLE = True
except ImportError:
    _CAN_AVAILABLE = False
    log.info("[CANService] python-can not installed — CAN disabled")


def _decode_0x100(data: bytes) -> dict[str, float]:
    if len(data) < 8:
        return {}
    cabin_temperature, cabin_hum, bay_temperature, bay_hum = struct.unpack_from(">hHhH", data)
    return {
        "cabin_temperature": cabin_temperature / 10.0,
        "cabin_humidity":    cabin_hum / 10.0,
        "bay_temperature":   bay_temperature / 10.0,
        "bay_humidity":      bay_hum / 10.0,
    }

def _decode_0x101(data: bytes) -> dict[str, float]:
    if len(data) < 2:
        return {}
    (afr,) = struct.unpack_from(">H", data)
    return {"afr": afr / 100.0}

def _decode_0x110(data: bytes) -> dict[str, float]:
    if len(data) < 4:
        return {}
    trunk_temperature, trunk_hum = struct.unpack_from(">hH", data)
    return {
        "trunk_temperature": trunk_temperature / 10.0,
        "trunk_humidity":    trunk_hum / 10.0,
    }

def _decode_0x111(data: bytes) -> dict[str, float]:
    if len(data) < 4:
        return {}
    gearbox_temperature, diff_temperature = struct.unpack_from(">hh", data)
    return {
        "gearbox_temperature": gearbox_temperature / 10.0,
        "diff_temperature":    diff_temperature / 10.0,
    }

def _decode_0x112(data: bytes) -> dict[str, float]:
    if len(data) < 2:
        return {}
    (fuel,) = struct.unpack_from(">H", data)
    return {"fuel_level": fuel / 10.0}


_DECODERS = {
    0x100: _decode_0x100,
    0x101: _decode_0x101,
    0x110: _decode_0x110,
    0x111: _decode_0x111,
    0x112: _decode_0x112,
}


class CANService:
    def __init__(
        self,
        bus: TelemetryBus,
        interface: str = "can0",
        bitrate: int = 500_000,
    ):
        self._telemetry_bus = bus
        self._interface = interface
        self._bitrate = bitrate
        self._running = False
        self._thread: Optional[threading.Thread] = None

    def channels(self) -> set:
        """Pico keys, only when python-can is installed and the interface exists."""
        if not _CAN_AVAILABLE or not os.path.exists(f"/sys/class/net/{self._interface}"):
            return set()
        keys = set()
        for dec in _DECODERS.values():
            keys |= set(dec(bytes(8)).keys())
        return keys

    def start(self) -> None:
        if not _CAN_AVAILABLE:
            log.info("[CANService] python-can unavailable — not starting")
            return
        self._running = True
        self._thread = threading.Thread(
            target=self._run, name="CANService", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._running = False

    def _run(self) -> None:
        while self._running:
            try:
                self._connect_and_read()
            except Exception as e:
                log.warning(f"[CANService] error: {e} — reconnecting in 5s")
                time.sleep(5)

    def _connect_and_read(self) -> None:
        with can.interface.Bus(  # type: ignore[attr-defined]
            channel=self._interface,
            interface="socketcan",
            bitrate=self._bitrate,
        ) as can_bus:
            self._send_time_sync(can_bus)
            while self._running:
                msg = can_bus.recv(timeout=1.0)
                if msg is None:
                    continue
                self._handle_frame(msg)

    def _handle_frame(self, msg: "can.Message") -> None:  # type: ignore[name-defined]
        arb_id = msg.arbitration_id

        if arb_id == 0x1F0:
            self._telemetry_bus.publish("can/heartbeat", None)
            return

        decoder = _DECODERS.get(arb_id)
        if decoder:
            values = decoder(bytes(msg.data))
            for key, value in values.items():
                self._telemetry_bus.publish(f"sensor/{key}", value)
        else:
            self._telemetry_bus.publish(f"can/raw/{arb_id:03X}", bytes(msg.data))

    def _send_time_sync(self, can_bus: "can.interface.Bus") -> None:  # type: ignore[name-defined]
        """Send current Unix time to nodes on 0x1FF."""
        try:
            ts = int(time.time())
            data = struct.pack(">I", ts) + b"\x00\x00\x00\x00"
            msg = can.Message(  # type: ignore[attr-defined]
                arbitration_id=0x1FF,
                data=data,
                is_extended_id=False,
            )
            can_bus.send(msg)
        except Exception as e:
            log.warning(f"[CANService] time sync failed: {e}")
