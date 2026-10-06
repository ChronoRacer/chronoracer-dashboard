"""thresholds.py — single lookup for a sensor's display thresholds, whichever
of the two sources (registry sensor_profiles.json or the OBD gauge catalog)
defines it. Registry wins when a key exists in both.
"""

_NA_LIMIT = 1e8


def _clean(v):
    """None for missing/non-numeric values and for the OBD_GAUGE_PROFILES
    "_NA = 10**9" sentinel (or anything else of that magnitude)."""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if abs(f) >= _NA_LIMIT else f


def threshold_for(key: str, profiles: dict, obd_profiles: list[dict]) -> dict | None:
    """Look up display thresholds for `key`: first in the registry `profiles`
    dict, then by key in the `obd_profiles` list. Returns None when the key is
    in neither source."""
    src = profiles.get(key)
    if src is None:
        src = next((p for p in obd_profiles if p.get("key") == key), None)
    if src is None:
        return None
    return {
        "label": src.get("displayName") or src.get("name") or key,
        "unit": src.get("unit", ""),
        "min": _clean(src.get("min")), "max": _clean(src.get("max")),
        "warning": _clean(src.get("warning")), "alarm": _clean(src.get("alarm")),
        "warningHi": _clean(src.get("warningHi")), "alarmHi": _clean(src.get("alarmHi")),
        "direction": src.get("alarmDirection", "high"),
    }
