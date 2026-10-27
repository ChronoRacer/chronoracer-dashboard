"""
registry.py — the one list every consumer uses: channel descriptions
(definitions.py) + this car's limits (CarProfile) + what the running sources
publish. Dash menus, alarms, the status-strip verdict, diagnostics, the drive
store and the uplink all read from here.
"""
import json
import os
import threading

from backend.channels.definitions import BY_KEY, CHANNELS, GROUPS, rename
import logging

log = logging.getLogger(__name__)

_FIELDS = ("warning", "alarm", "warningHi", "alarmHi")
_OLD_DEFAULTS = {   # sensor_profiles.DEFAULT_SENSOR_PROFILES (warning, alarm) before 2026-10-06
    "oil_temperature": (100, 110), "water_temperature": (95, 100), "oil_pressure": (2.0, 1.5),
    "brake_temp_fl": (200, 280), "brake_temp_fr": (200, 280), "brake_temp_rl": (200, 280),
    "brake_temp_rr": (200, 280), "tire_pressure_fl": (1.8, 1.5), "tire_pressure_fr": (1.8, 1.5),
    "tire_pressure_rl": (1.7, 1.4), "tire_pressure_rr": (1.7, 1.4),
    "ambient_temperature": (35, 40),
}
_ORDER = {c["key"]: i for i, c in enumerate(CHANNELS)}


class ChannelRegistry:
    def __init__(self, profile, available: set, owner: dict | None = None):
        self._profile = profile
        self.available = set(available)
        self._owner = dict(owner or {})
        self._lock = threading.Lock()
        self._listeners = []

    def _entry(self, c: dict, limits: dict) -> dict:
        lim = limits.get(c["key"], {})
        e = {"key": c["key"], "name": c["short"], "label": c["label"], "unit": c["unit"],
             "min": lim.get("min", c["min"]), "max": lim.get("max", c["max"]),
             "alarmDirection": lim.get("direction", c["direction"]), "group": c["group"],
             "byKey": True, "sensorIndex": -1, "available": c["key"] in self.available}
        for f in _FIELDS:
            e[f] = lim.get(f)
        return e

    def entries(self) -> list:
        limits = self._profile.limits()
        rows = [self._entry(c, limits) for c in CHANNELS if c["gauge"] and c["key"] in self.available]
        return sorted(rows, key=lambda e: (GROUPS.index(e["group"]), _ORDER[e["key"]]))

    def entry(self, key: str):
        c = BY_KEY.get(key)
        return self._entry(c, self._profile.limits()) if c else None

    @staticmethod
    def _threshold(e: dict) -> dict:
        # One shape for every reader: the verdict / ETA code (label, direction)
        # and OverlayManager (displayName, alarmDirection).
        return {"label": e["name"], "displayName": e["name"], "unit": e["unit"],
                "min": e["min"], "max": e["max"], "direction": e["alarmDirection"],
                "alarmDirection": e["alarmDirection"], **{f: e[f] for f in _FIELDS}}

    def threshold(self, key: str):
        """Scale + limits for any described key (thresholds may be None)."""
        e = self.entry(key)
        return self._threshold(e) if e else None

    def thresholds(self) -> dict:
        """Channels of this car that have at least one threshold — alarms and
        the status-strip verdict."""
        return {e["key"]: self._threshold(e) for e in self.entries()
                if any(e[f] is not None for f in _FIELDS)}

    def catalog(self) -> list:
        """Every described channel with source/category and live/planned —
        the shape the drive store (and the archived diagnostics panel) expects."""
        return [{"key": c["key"], "label": c["label"], "unit": c["unit"],
                 "source": c["source"], "category": c["category"], "group": c["group"],
                 "status": "live" if c["key"] in self.available else "planned",
                 "owner": self._owner.get(c["key"], "")} for c in CHANNELS]

    def set_limit(self, key: str, values: dict) -> bool:
        """Only the fields given change (a pit wall sending just "warning" keeps
        the alarm)."""
        if key not in BY_KEY:
            return False
        with self._lock:
            self._profile.set_limit(key, values)
        for cb in list(self._listeners):
            cb()
        return True

    def on_change(self, callback) -> None:
        self._listeners.append(callback)


def migrate_sensor_profiles(path: str, profile, owner_car: str = "mx5_nc") -> None:
    """The retired sensor_profiles.json described the MX-5's add-on senders:
    its edited thresholds go to that car's entry in car_limits.json (never to
    the current car), once; the file is then renamed *.migrated. Both files
    live in the state directory (backend/app/state_dir.py)."""
    from backend.cars.profile import CarProfile
    profile = CarProfile(owner_car, {}, profile._limits_path)
    if not os.path.exists(path):
        return
    try:
        with open(path) as f:
            old = json.load(f)
    except (OSError, ValueError) as e:
        log.warning(f"[channels] {path} unreadable ({e}) — not migrated")
        return
    for key, p in (old or {}).items():
        if not isinstance(p, dict):
            continue
        pair = (p.get("warning"), p.get("alarm"))
        if None in pair or _OLD_DEFAULTS.get(key) == pair or rename(key) not in BY_KEY:
            continue                      # default, incomplete, or a channel that no longer exists
        vals = {"warning": pair[0], "alarm": pair[1]}
        for f in ("warningHi", "alarmHi"):
            if p.get(f) is not None:
                vals[f] = p[f]
        profile.set_limit(rename(key), vals)
    os.replace(path, path + ".migrated")
    log.info(f"[channels] {path} → car_limits.json ({owner_car})")
