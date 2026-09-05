"""
OBDService — polls OBD-II PIDs via python-obd and publishes to TelemetryBus.

Device: /dev/ttyUSB0 (Vgate vLinker FS, ELM327-class)
Car:    2007 Mazda MX-5 NC (2.0 MZR LF-VE) → ISO 15765-4 CAN, 500 kbps, 11-bit.

PIDs polled: RPM, THROTTLE_POS, ENGINE_LOAD, COOLANT_TEMP
  - OIL_TEMP (015C) dropped: NOT exposed on the NC's generic OBD-II (always null,
    wasted round-trip). oil_temperature comes from our own analog sensor via CAN.
  - SPEED dropped: GPS speed is more accurate / lower-latency for track use.
Topics: sensor/obd_{pid_name_lower}

NOTE (future): ELM327 is request/response (~1 PID per round-trip → ~3-10 Hz
total). The planned upgrade is passive CAN sniffing of the NC's broadcast frames
(50-100 Hz) over SocketCAN. Sniffing CANNOT get request-only data (DTCs,
freeze-frame, readiness monitors, VIN, Mode 06), so this OBD-request path stays
as the diagnostics channel even after sniffing lands.

Reconnects with 5s backoff on failure.
"""
import threading
import time
from typing import Optional

from services.telemetry_bus import TelemetryBus

try:
    import obd
    _OBD_AVAILABLE = True
except ImportError:
    _OBD_AVAILABLE = False
    print("[OBDService] python-obd not installed — OBD disabled")

# Lean PID set for the NC: only values that are (a) on generic OBD-II for this car
# and (b) not better sourced elsewhere (oil temp = our analog sensor; speed = GPS).
_PIDS = [
    "RPM",
    "THROTTLE_POS",
    "ENGINE_LOAD",
    "COOLANT_TEMP",
]

# ISO 15765-4 CAN, 11-bit, 500 kbps — the NC's protocol. Pinning it skips
# python-obd's auto-detect handshake (faster, deterministic connect).
_OBD_PROTOCOL = "6"

_POLL_INTERVAL = 0.1  # target cap; real rate is round-trip bound (~few-10 Hz)
_NULL_LOG_THRESHOLD = 50  # consecutive nulls before logging a PID as silent


class OBDService:
    def __init__(
        self,
        bus: TelemetryBus,
        port: str = "/dev/ttyUSB0",
    ):
        self._bus = bus
        self._port = port
        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._last_state: Optional[str] = None   # dedupe status publishes

    def _emit_status(self, state: str, connected: bool, protocol=None) -> None:
        """Publish the real OBD link status on the bus (deduped on state).
        state: 'connected' | 'disconnected' | 'unavailable'."""
        if state == self._last_state:
            return
        self._last_state = state
        try:
            self._bus.publish("event/obd_status", {
                "connected": connected,
                "state":     state,
                "port":      self._port,
                "protocol":  protocol,
                "ts":        time.time(),
            })
        except Exception:
            pass

    def start(self) -> None:
        if not _OBD_AVAILABLE:
            print("[OBDService] python-obd unavailable — not starting")
            self._emit_status("unavailable", False)
            return
        self._running = True
        self._thread = threading.Thread(
            target=self._run, name="OBDService", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._running = False

    def _run(self) -> None:
        while self._running:
            try:
                self._connect_and_poll()
                # Backoff on the normal-return path too: if the link connects and
                # is_connected() flips false immediately (flaky adapter), the poll
                # loop exits at once and without this we'd reconnect in a tight
                # churn. The exception/initial-fail paths have their own sleeps.
                if self._running:
                    time.sleep(2)
            except Exception as e:
                print(f"[OBDService] error: {e} — retrying in 5s")
                time.sleep(5)

    def _connect_and_poll(self) -> None:
        connection = obd.OBD(  # type: ignore[attr-defined]
            portstr=self._port,
            baudrate=115200,
            protocol=_OBD_PROTOCOL,  # NC = ISO 15765-4 CAN 11/500
            fast=True,               # stop reading at the ELM prompt → higher rate
        )
        if not connection.is_connected():
            print(f"[OBDService] failed to connect on {self._port}")
            self._emit_status("disconnected", False)
            connection.close()  # release the serial port so the retry can reopen it
            time.sleep(5)
            return

        try:
            proto = connection.protocol_name()  # type: ignore[attr-defined]
        except Exception:
            proto = None
        print(f"[OBDService] connected on {self._port} ({proto})")
        self._emit_status("connected", True, protocol=proto)
        # Per-PID consecutive-null tracking so a silently-dropping PID is visible
        # in the logs instead of just vanishing from the dash.
        null_counts = {pid: 0 for pid in _PIDS}
        try:
            while self._running and connection.is_connected():
                t0 = time.monotonic()
                for pid_name in _PIDS:
                    try:
                        cmd = obd.commands[pid_name]  # type: ignore[attr-defined]
                        response = connection.query(cmd)
                        if not response.is_null():
                            value = response.value.magnitude
                            topic = f"sensor/obd_{pid_name.lower()}"
                            self._bus.publish(topic, float(value))
                            if null_counts[pid_name] >= _NULL_LOG_THRESHOLD:
                                print(f"[OBDService] PID {pid_name} responding again")
                            null_counts[pid_name] = 0
                        else:
                            null_counts[pid_name] += 1
                            if null_counts[pid_name] == _NULL_LOG_THRESHOLD:
                                print(f"[OBDService] PID {pid_name} not responding "
                                      f"({_NULL_LOG_THRESHOLD} cycles) — unsupported or dropped")
                    except Exception:
                        pass
                elapsed = time.monotonic() - t0
                sleep = _POLL_INTERVAL - elapsed
                if sleep > 0:
                    time.sleep(sleep)
        finally:
            self._emit_status("disconnected", False)
            connection.close()
