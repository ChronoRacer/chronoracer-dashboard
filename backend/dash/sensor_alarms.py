"""
SensorAlarms — the sensor alarms on the driver's screen.

An alarm is raised when a channel reaches its alarm threshold and goes when
the value has come back past it (with hysteresis) or the driver acknowledges
it. The warning threshold raises nothing here: it only colours the gauges
(frontend/dash/modules).
"""

import threading
import time
from typing import Any

from backend.data_bus.telemetry_bus import TelemetryBus

# How far below a threshold the value must fall before the alarm clears.
# Prevents rapid on/off flickering when a sensor sits right at the threshold.
_ALARM_HYSTERESIS_PCT    = 0.02   # 2 % of the threshold value


class SensorAlarms:
    def __init__(self, bus: TelemetryBus, sensor_profiles: dict):
        """
        sensor_profiles: {key: thresholds} — ChannelRegistry.thresholds()
        """
        self._lock        = threading.RLock()
        self._profiles    = sensor_profiles
        self._alarms: dict[str, dict] = {}   # sensor key → its active alarm

        bus.subscribe_prefix("sensor/", self._on_sensor)

    # ── Profile updates ───────────────────────────────────────────────────────

    def update_profiles(self, sensor_profiles: dict) -> None:
        with self._lock:
            self._profiles = sensor_profiles

    # ── Sensor alarm handling (auto-managed) ──────────────────────────────────

    def _on_sensor(self, topic: str, data: Any) -> None:
        key = topic[len("sensor/"):]
        try:
            value = float(data)
        except (TypeError, ValueError):
            return

        with self._lock:
            profile = self._profiles.get(key)
            if not profile:
                return

            # Coerce the threshold: a present-but-null or string value in the profile
            # must not raise inside the comparison below (the exception would be
            # swallowed by the bus and the alarm would silently never fire). An
            # unusable threshold falls back to "never triggers".
            inf = float("inf")
            direction   = profile.get("alarmDirection", "high")
            try:
                alarm_thr = float(profile.get("alarm"))
            except (TypeError, ValueError):
                alarm_thr = -inf if direction == "low" else inf  # a bound that never trips
            disp_name   = profile.get("displayName", key)

            in_alarm = value <= alarm_thr if direction == "low" else value >= alarm_thr
            existing = self._alarms.get(key)

            if not in_alarm:
                # Back past the threshold — apply hysteresis before clearing to
                # prevent rapid flicker when the sensor sits right at the threshold.
                if existing:
                    thr  = existing["threshold"]
                    hyst = max(abs(thr) * _ALARM_HYSTERESIS_PCT, 0.1)
                    # "low" alarm: fired when value dropped below thr — clear only
                    # when it has recovered sufficiently above thr.
                    # "high" alarm: fired when value exceeded thr — clear only when
                    # it has fallen sufficiently below thr.
                    still_near = (value <= thr + hyst) if direction == "low" else (value >= thr - hyst)
                    if still_near:
                        existing["value"] = round(value, 2)
                        return
                self._alarms.pop(key, None)
                return

            if existing:
                existing["value"]     = round(value, 2)
                existing["threshold"] = alarm_thr
            else:
                self._alarms[key] = {
                    "sensor_key":   key,
                    "display_name": disp_name,
                    "value":        round(value, 2),
                    "threshold":    alarm_thr,
                    "created_ts":   time.time(),
                }

    # ── The driver's OK ───────────────────────────────────────────────────────

    def acknowledge_all(self) -> None:
        """Dismiss every sensor alarm."""
        with self._lock:
            self._alarms.clear()

    # ── Queries ───────────────────────────────────────────────────────────────

    def active(self) -> list[dict]:
        """All active alarms, oldest first.

        Returns per-alarm copies, not the live dicts: acquisition threads mutate
        value/threshold under the lock, and the GUI thread reads these fields after
        the lock is released, so handing out live references let it read a dict
        mid-update (mismatched value/threshold)."""
        with self._lock:
            return [
                dict(o)
                for o in sorted(self._alarms.values(), key=lambda o: o["created_ts"])
            ]
