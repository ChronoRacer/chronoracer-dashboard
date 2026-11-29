"""How long a channel's last reading still counts as live — shared by the
dash (value freshness) and the sensor alarms (when an acknowledged alarm of
a silent channel ends)."""

# A sensor counts as "no reading" (dash shows "—") until its bus key has been
# received, and again once it stops updating for this long. TPMS sensors only
# transmit every few minutes, so they get a much longer window.
_SENSOR_STALE_SECS      = 30.0
_SENSOR_STALE_SECS_TPMS = 600.0


def sensor_stale_after(key: str) -> float:
    return _SENSOR_STALE_SECS_TPMS if key.startswith("tire_pressure") else _SENSOR_STALE_SECS
