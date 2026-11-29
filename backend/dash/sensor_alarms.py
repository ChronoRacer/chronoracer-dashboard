"""
SensorAlarms — the sensor alarms on the driver's screen.

An alarm is raised when a channel reaches its alarm threshold and goes when
the value has come back past it (with hysteresis). The screen shows it in
one of two places, and this class says which:

    waiting        on the bar at the top, until the driver's OK
    acknowledged   a badge at the bottom, after the OK, for as long as it lasts
    held           a badge too: an alarm back within a minute of its value
                   coming back is kept off the bar for the rest of that
                   minute, so that a value swinging around its threshold does
                   not slide the bar in again and again

The warning threshold raises nothing here: it only colours the gauges
(frontend/dash/modules).
"""

import math
import threading
import time
from typing import Any, Callable, Iterable

from backend.channels.stale import sensor_stale_after
from backend.data_bus.telemetry_bus import TelemetryBus

# How far back past a threshold the value must come before the alarm clears.
# Prevents rapid on/off flickering when a sensor sits right at the threshold.
_ALARM_HYSTERESIS_PCT    = 0.02   # 2 % of the threshold value

# An alarm raised again this soon after its value had come back is held off
# the bar until this long has passed since then.
_RETURN_HOLD_SECS        = 60.0


class SensorAlarms:
    def __init__(self, bus: TelemetryBus, sensor_profiles: dict,
                 clock: Callable[[], float] = time.monotonic):
        """
        sensor_profiles: {key: thresholds} — ChannelRegistry.thresholds()
        """
        self._clock       = clock
        self._lock        = threading.RLock()
        self._profiles    = sensor_profiles
        self._alarms: dict[str, dict] = {}   # sensor key → its active alarm
        self._came_back: dict[str, float] = {}   # sensor key → when its alarm last ended by the value coming back

        bus.subscribe_prefix("sensor/", self._on_sensor)

    # ── Profile updates ───────────────────────────────────────────────────────

    def update_profiles(self, sensor_profiles: dict) -> None:
        """New limits. The alarms that are up are judged by them at once, by
        their last value: a tire pressure sensor reports only every few
        minutes, and a limit moved away or taken off must not leave its alarm
        up until then."""
        with self._lock:
            self._profiles = sensor_profiles
            for key, alarm in list(self._alarms.items()):
                self._judge(key, alarm["value"], reading=False)

    # ── Sensor alarm handling (auto-managed) ──────────────────────────────────

    def _on_sensor(self, topic: str, data: Any) -> None:
        key = topic[len("sensor/"):]
        try:
            value = float(data)
        except (TypeError, ValueError):
            return

        with self._lock:
            self._judge(key, value, reading=True)

    def _judge(self, key: str, value: float, reading: bool) -> None:
        """Raise, keep or end the channel's alarm for this value. The caller
        holds the lock. `reading` is False when the value is an alarm's last
        one, judged again by new limits: the channel has not reported."""
        profile = self._profiles.get(key)
        existing = self._alarms.get(key)
        if not profile:
            if existing:
                del self._alarms[key]        # a channel without limits has no alarm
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

        in_alarm = value <= alarm_thr if direction == "low" else value >= alarm_thr
        if not in_alarm and existing and existing["threshold"] == alarm_thr:
            # Back past the threshold the alarm was raised at: it holds through a
            # band beyond it, so a sensor sitting right at the threshold does not
            # flicker. A threshold that has changed gets no band: the alarm stays
            # only if the new one still covers the value.
            hyst = max(abs(alarm_thr) * _ALARM_HYSTERESIS_PCT, 0.1)
            in_alarm = (value <= alarm_thr + hyst) if direction == "low" else (value >= alarm_thr - hyst)

        if not in_alarm:
            if existing:
                del self._alarms[key]
                if reading:
                    self._came_back[key] = self._clock()
            return
        if existing is None:
            existing = self._alarms[key] = {
                "sensor_key":   key,
                "display_name": profile.get("displayName", key),
                "created_ts":   time.time(),
                "acknowledged": False,
                "held_until":   self._came_back.pop(key, -math.inf) + _RETURN_HOLD_SECS,
            }
        existing["value"]     = round(value, 2)
        existing["threshold"] = alarm_thr
        if reading:
            existing["seen"]  = self._clock()    # the last reading that kept it up

    # ── The driver's OK ───────────────────────────────────────────────────────

    def acknowledge(self, sensor_keys: Iterable[str]) -> None:
        """The driver's OK for the alarms of these channels: the ones the
        screen had on its bar. Each stays, acknowledged, until its value comes
        back or its channel goes silent (see active()). An alarm raised since
        the screen last looked is not among them: it has not been shown yet."""
        with self._lock:
            for key in sensor_keys:
                alarm = self._alarms.get(key)
                if alarm:
                    alarm["acknowledged"] = True

    def recall_all(self) -> None:
        """Every alarm that is a badge, acknowledged or held, waits on the bar
        again: the driver asked to see them."""
        with self._lock:
            for o in self._alarms.values():
                o["acknowledged"] = False
                o["held_until"] = -math.inf

    @staticmethod
    def _silent(alarm: dict, now: float) -> bool:
        """Its channel has not reported for as long as it takes a gauge to show "—"."""
        return now - alarm["seen"] > sensor_stale_after(alarm["sensor_key"])

    # ── Queries ───────────────────────────────────────────────────────────────

    def active(self) -> list[dict]:
        """All active alarms, oldest first, each with `acknowledged` and `held`
        (see the top of the file); one that is neither waits on the bar.

        An acknowledged alarm whose channel has stopped reporting is dropped
        here: its gauge shows "—" by then and nothing would ever clear it. One
        the driver has not acknowledged stays until the OK.

        Returns per-alarm copies, not the live dicts: acquisition threads mutate
        value/threshold under the lock, and the GUI thread reads these fields after
        the lock is released, so handing out live references let it read a dict
        mid-update (mismatched value/threshold)."""
        with self._lock:
            now = self._clock()
            for key in [k for k, o in self._alarms.items() if o["acknowledged"] and self._silent(o, now)]:
                del self._alarms[key]
            return [
                dict(o, held=not o["acknowledged"] and now < o["held_until"])
                for o in sorted(self._alarms.values(), key=lambda o: o["created_ts"])
            ]
