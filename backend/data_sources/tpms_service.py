"""
TPMSService — reads TPMS sensor data via rtl_433 subprocess.

Launches: rtl_433 -F json -R 161 -f 433920000
Reads stdout line-by-line, parses JSON.
Maps sensor IDs to wheel positions (FL/FR/RL/RR) via TPMS_ID_MAP in config.
Publishes: sensor/tire_pressure_{wheel} (pressure in bar)

Restarts subprocess on crash.
"""
import json
import shutil
import subprocess
import threading
import time
from typing import Optional

from backend.data_bus.telemetry_bus import TelemetryBus
import logging

log = logging.getLogger(__name__)


# PSI to bar conversion
_PSI_TO_BAR = 0.0689476


class TPMSService:
    def __init__(
        self,
        bus: TelemetryBus,
        rtl433_args: Optional[list[str]] = None,
        tpms_id_map: Optional[dict] = None,
    ):
        """
        tpms_id_map: {sensor_id_hex_str: "fl"/"fr"/"rl"/"rr"}
                     e.g. {"0xABCD1234": "fl"}
        """
        self._bus = bus
        self._rtl433_args = rtl433_args or ["-F", "json", "-R", "161", "-f", "433920000"]
        self._id_map: dict[int, str] = {}
        if tpms_id_map:
            for k, v in tpms_id_map.items():
                try:
                    self._id_map[int(k, 16)] = v
                except (ValueError, TypeError):
                    pass

        self._running = False
        self._thread: Optional[threading.Thread] = None
        self._proc: Optional[subprocess.Popen] = None

    def channels(self) -> set:
        """Tyre keys, only if rtl_433 can run at all (else _run gives up at once)."""
        if not shutil.which("rtl_433"):
            return set()
        return {f"tire_pressure_{w}" for w in ("fl", "fr", "rl", "rr")}

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(
            target=self._run, name="TPMSService", daemon=True
        )
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        # Kill the rtl_433 child so the blocking `for line in proc.stdout` returns
        # and the RTL-SDR dongle is released (otherwise a restart can't reopen it).
        proc = self._proc
        if proc is not None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if self._thread is not None:
            self._thread.join(timeout=3)

    def _run(self) -> None:
        while self._running:
            try:
                self._launch_rtl433()
            except FileNotFoundError:
                log.warning("[TPMSService] rtl_433 not found — TPMS disabled")
                return
            except Exception as e:
                log.warning(f"[TPMSService] error: {e} — restarting in 5s")
            # rtl_433 exited (crash, EOF, or transient) — back off before respawn
            # so a device that fails immediately can't pin the CPU in a tight loop.
            if self._running:
                time.sleep(5)

    def _launch_rtl433(self) -> None:
        cmd = ["rtl_433"] + self._rtl433_args
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        self._proc = proc
        log.info("[TPMSService] rtl_433 started")
        try:
            for line in proc.stdout:  # type: ignore[union-attr]
                if not self._running:
                    break
                line = line.strip()
                if not line:
                    continue
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError:
                    continue
                # A single malformed reading (non-numeric pressure/temp) must not
                # tear down the reader and force a full rtl_433 restart.
                try:
                    self._handle_payload(payload)
                except (ValueError, TypeError) as e:
                    log.warning(f"[TPMSService] bad reading skipped: {e}")
        finally:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                pass
            self._proc = None

    def _handle_payload(self, payload: dict) -> None:
        # rtl_433 TPMS protocol 161 fields: id, pressure_PSI, temperature_C, etc.
        sensor_id = payload.get("id")
        if sensor_id is None:
            return

        # Normalise ID to int
        try:
            sid = int(sensor_id)
        except (ValueError, TypeError):
            try:
                sid = int(str(sensor_id), 16)
            except (ValueError, TypeError):
                return

        # Determine wheel from id map; skip unknown IDs
        wheel = self._id_map.get(sid)
        if wheel is None:
            # Unknown sensor — publish with raw ID so user can configure
            topic = f"sensor/tpms_unknown_{sid:08X}"
            pressure_psi = payload.get("pressure_PSI")
            if pressure_psi is not None:
                self._bus.publish(topic, float(pressure_psi) * _PSI_TO_BAR)
            return

        pressure_psi = payload.get("pressure_PSI")
        if pressure_psi is not None:
            bar = float(pressure_psi) * _PSI_TO_BAR
            self._bus.publish(f"sensor/tire_pressure_{wheel}", bar)

        # Also publish temperature if available
        temp = payload.get("temperature_C")
        if temp is not None:
            self._bus.publish(f"sensor/tpms_temp_{wheel}", float(temp))
