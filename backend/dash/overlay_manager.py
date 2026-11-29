"""
OverlayManager — the sensor alarms on the driver's screen.

Priority (topmost first):
  PRIORITY_CRITICAL (3) — sensor value >= alarm threshold    → auto-managed
  PRIORITY_WARNING  (2) — sensor value >= warning threshold  → auto-managed

An overlay appears when a channel crosses its threshold and goes when the
value has come back past it (with hysteresis) or the driver acknowledges it.
"""

import threading
import time
import uuid
from typing import Any

from backend.data_bus.telemetry_bus import TelemetryBus

# ── Priority constants ─────────────────────────────────────────────────────────
PRIORITY_CRITICAL = 3
PRIORITY_WARNING  = 2

# How far below a threshold the value must fall before the alarm/warning clears.
# Prevents rapid on/off flickering when a sensor sits right at the threshold.
_ALARM_HYSTERESIS_PCT    = 0.02   # 2 % of the threshold value

_TYPE_NAME = {
    PRIORITY_CRITICAL: "CRITICAL_ALARM",
    PRIORITY_WARNING:  "WARNING",
}


class OverlayManager:
    def __init__(self, bus: TelemetryBus, sensor_profiles: dict):
        """
        sensor_profiles: {key: thresholds} — ChannelRegistry.thresholds()
        """
        self._lock        = threading.RLock()
        self._profiles    = sensor_profiles
        self._overlays: dict[str, dict] = {}   # id → overlay dict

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

            # Coerce thresholds: a present-but-null or string value in the profile
            # must not raise inside the comparison below (the exception would be
            # swallowed by the bus and the alarm would silently never fire). An
            # unusable threshold falls back to "never triggers" for that side.
            inf = float("inf")
            direction   = profile.get("alarmDirection", "high")
            miss = -inf if direction == "low" else inf  # a bound that never trips
            try:
                alarm_thr = float(profile.get("alarm"))
            except (TypeError, ValueError):
                alarm_thr = miss
            try:
                warning_thr = float(profile.get("warning"))
            except (TypeError, ValueError):
                warning_thr = miss
            disp_name   = profile.get("displayName", key)

            if direction == "low":
                in_alarm   = value <= alarm_thr
                in_warning = (not in_alarm) and value <= warning_thr
            else:
                in_alarm   = value >= alarm_thr
                in_warning = (not in_alarm) and value >= warning_thr

            if in_alarm:
                priority  = PRIORITY_CRITICAL
                threshold = alarm_thr
            elif in_warning:
                priority  = PRIORITY_WARNING
                threshold = warning_thr
            else:
                # Outside both thresholds — apply hysteresis before clearing to
                # prevent rapid flicker when the sensor sits right at the threshold.
                existing = self._find_sensor_overlay(key)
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
                self._clear_sensor_overlay(key)
                return

            existing = self._find_sensor_overlay(key)
            if existing:
                existing["value"]     = round(value, 2)
                existing["priority"]  = priority
                existing["type"]      = _TYPE_NAME[priority]
                existing["threshold"] = threshold
            else:
                oid = str(uuid.uuid4())
                self._overlays[oid] = {
                    "id":           oid,
                    "type":         _TYPE_NAME[priority],
                    "priority":     priority,
                    "message":      "",
                    "sensor_key":   key,
                    "display_name": disp_name,
                    "value":        round(value, 2),
                    "threshold":    threshold,
                    "created_ts":   time.time(),
                    "expires_at":   None,
                    "ack_required": True,
                    "ack_state":    "pending",
                    "source":       "system",
                    "metadata":     {},
                }

    def _find_sensor_overlay(self, key: str) -> dict | None:
        for o in self._overlays.values():
            if o.get("sensor_key") == key:
                return o
        return None

    def _clear_sensor_overlay(self, key: str) -> None:
        ids = [oid for oid, o in self._overlays.items() if o.get("sensor_key") == key]
        for oid in ids:
            del self._overlays[oid]

    # ── The driver's OK ───────────────────────────────────────────────────────

    def acknowledge_all_sensor_overlays(self) -> None:
        """Dismiss all CRITICAL/WARNING sensor overlays."""
        with self._lock:
            ids = [
                oid for oid, o in self._overlays.items()
                if o["type"] in ("CRITICAL_ALARM", "WARNING")
            ]
            for oid in ids:
                del self._overlays[oid]

    # ── Queries ───────────────────────────────────────────────────────────────

    def get_active_overlays(self) -> list[dict]:
        """All active overlays, sorted by priority desc (CRITICAL first).

        Returns per-overlay copies, not the live dicts: acquisition threads mutate
        value/threshold under the lock, and the GUI thread reads these fields after
        the lock is released, so handing out live references let it read a dict
        mid-update (mismatched value/threshold)."""
        with self._lock:
            return [
                dict(o)
                for o in sorted(
                    self._overlays.values(),
                    key=lambda o: (-o["priority"], o["created_ts"]),
                )
            ]

    def has_sensor_alarms(self) -> bool:
        """True if any CRITICAL/WARNING sensor overlay is active."""
        with self._lock:
            return any(
                o["type"] in ("CRITICAL_ALARM", "WARNING")
                for o in self._overlays.values()
            )

    # ── Backward-compat shims (used by existing Dashboard code) ───────────────

    def acknowledge_all(self) -> None:
        """Compat: clears CRITICAL/WARNING sensor overlays only."""
        self.acknowledge_all_sensor_overlays()

    def has_alarms(self) -> bool:
        return self.has_sensor_alarms()

    def has_warnings(self) -> bool:
        with self._lock:
            return len(self._overlays) > 0
