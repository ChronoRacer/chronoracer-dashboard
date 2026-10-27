"""
DriverManager — driver profiles with multiple named layout configs (max 5 each).

Data format (driver_profiles.json):
{
    "activeProfile": "Milosz",
    "profiles": {
        "Milosz": {
            "role": "driver",
            "activeConfig": 0,
            "configs": [
                {"name": "Race",       "slots": [...]},
                {"name": "Qualifying", "slots": [...]}
            ]
        }
    }
}

Legacy migration: profiles with "slots" (no "configs") are upgraded automatically.
"""
import copy
import json
import os
import shutil
import threading
from typing import Any, Optional

from backend.data_bus.telemetry_bus import TelemetryBus
import logging

log = logging.getLogger(__name__)

# Default file, relative to the CWD; main() passes the one in the state
# directory (backend/app/state_dir.py). Pre-migration backups sit next to it.
DRIVER_PROFILES_FILE = "driver_profiles.json"
_BACKUP_SUFFIX_V2 = ".pre-v2"
_BACKUP_SUFFIX_V3 = ".pre-v3"

PROFILE_VERSION = 3

_DEFAULT_SLOTS = [
    {"module": 1, "config": {"sensorKey": "coolant_temp", "style": 1}},   # left = coolant gauge (OBD)
    {"module": 7, "config": {}},   # centre = RaceInfo (shows race position) by default
    {"module": 4, "config": {"sensors": [                         # right = 4 OBD dials
        "rpm", "throttle", "coolant_temp", "intake_temp"]}},
]

_DEFAULT_DATA: dict[str, Any] = {
    "version": PROFILE_VERSION,
    "profiles": {
        "Default": {
            "activeConfig": 0,
            "configs": [{"name": "Default", "slots": _DEFAULT_SLOTS}],
        }
    },
    "activeProfile": "Default",
}

MAX_CONFIGS = 8

# v1 profiles stored sensors as indices into the old analog registry
# (sensor_profiles.DEFAULT_SENSOR_PROFILES, retired 2026-10-06), in this order.
_LEGACY_INDEX_KEYS = ["oil_temp", "coolant_temp", "oil_pressure", "brake_temp_fl", "brake_temp_fr",
                      "brake_temp_rl", "brake_temp_rr", "tire_pressure_fl", "tire_pressure_fr",
                      "tire_pressure_rl", "tire_pressure_rr", "ambient_temp"]
# Index 12 was the synthetic "simulated_temp" channel, removed 2026-10-18: a
# v1 slot that showed it migrates to no sensor.


def _migrate_v1_to_v2(data: dict) -> dict:
    """Remap legacy module indices (0-8) to the new module ids (1-7), carrying
    a per-slot `style` and turning numeric sensor indices into sensor keys."""
    from backend.dash.modules import migrate_legacy_slot
    idx_to_key = dict(enumerate(_LEGACY_INDEX_KEYS))
    for profile in data.get("profiles", {}).values():
        for cfg in profile.get("configs", []):
            for slot in cfg.get("slots", []):
                new_id, style = migrate_legacy_slot(slot.get("module", 0))
                slot["module"] = new_id
                conf = slot.setdefault("config", {})
                conf.setdefault("style", style)
                if isinstance(conf.get("sensors"), list):
                    conf["sensors"] = [idx_to_key[s] if isinstance(s, int) else s
                                        for s in conf["sensors"]
                                        if not isinstance(s, int) or s in idx_to_key]
    data["version"] = 2
    return data


def _migrate_v2_to_v3(data: dict) -> dict:
    """Channel keys renamed to what they measure (docs/specs/2026-10-06-kanaly-auta-design.md)."""
    from backend.channels.definitions import rename
    for profile in data.get("profiles", {}).values():
        for cfg in profile.get("configs", []):
            for slot in cfg.get("slots", []):
                conf = slot.get("config") or {}
                for f in ("sensorKey", "sensorKeyA", "sensorKeyB"):
                    if isinstance(conf.get(f), str):
                        conf[f] = rename(conf[f])
                if isinstance(conf.get("sensors"), list):
                    conf["sensors"] = [rename(s) if isinstance(s, str) else s for s in conf["sensors"]]
    data["version"] = 3
    return data


def _migrate(data: dict) -> dict:
    if data.get("version", 1) < 2:
        data = _migrate_v1_to_v2(data)
    if data.get("version", 2) < 3:
        data = _migrate_v2_to_v3(data)
    return data


class DriverManager:
    def __init__(self, bus: Optional[TelemetryBus] = None, path: str = DRIVER_PROFILES_FILE):
        self._bus = bus
        self._path = path
        self._lock = threading.RLock()
        self._migrated_in_memory = False
        self._data = self._load()
        self._pending_driver: Optional[str] = None

    def load_version(self) -> int:
        with self._lock:
            return self._data.get("version", 1)

    # ── persistence ───────────────────────────────────────────────────────────

    def _load(self) -> dict:
        if not os.path.exists(self._path):
            self._save(_DEFAULT_DATA)
            return copy.deepcopy(_DEFAULT_DATA)
        try:
            with open(self._path, "r") as f:
                data = json.load(f)
            if not data or "profiles" not in data:
                return copy.deepcopy(_DEFAULT_DATA)
            # Migrate legacy format: "slots" → "configs"
            changed = False
            for profile in data["profiles"].values():
                if "slots" in profile and "configs" not in profile:
                    profile["configs"] = [{"name": "Default", "slots": profile.pop("slots")}]
                    profile.setdefault("activeConfig", 0)
                    changed = True
                elif "configs" not in profile:
                    profile["configs"] = [{"name": "Default", "slots": copy.deepcopy(_DEFAULT_SLOTS)}]
                    profile.setdefault("activeConfig", 0)
                    changed = True
            # One-time migrations, backup first: legacy module ids (v1 → v2),
            # channel keys renamed to what they measure (v2 → v3).
            version = data.get("version", 1)
            if version < PROFILE_VERSION:
                backup = self._path + (_BACKUP_SUFFIX_V2 if version < 2 else _BACKUP_SUFFIX_V3)
                if not os.path.exists(backup):
                    try:
                        shutil.copyfile(self._path, backup)
                    except Exception as e:
                        log.warning(f"[DriverManager] backup error: {e}")
                        # Can't guarantee a pre-migration backup was written —
                        # don't run the destructive on-disk rewrite. Migrate in
                        # memory only, for this session; driver_profiles.json
                        # stays byte-identical on disk.
                        self._migrated_in_memory = True
                        return _migrate(data)
                data = _migrate(data)
                changed = True
            if changed:
                self._save(data)
            return data
        except Exception as e:
            log.warning(f"[DriverManager] load error: {e}")
            return copy.deepcopy(_DEFAULT_DATA)

    def _save(self, data: dict) -> None:
        data.setdefault("version", PROFILE_VERSION)
        try:
            tmp_path = self._path + ".tmp"
            with open(tmp_path, "w") as f:
                json.dump(data, f, indent=4)
            os.replace(tmp_path, self._path)
        except Exception as e:
            log.warning(f"[DriverManager] save error: {e}")

    def _profile(self, name: str) -> dict:
        """Return profile dict, creating it with defaults if absent."""
        profiles = self._data.setdefault("profiles", {})
        if name not in profiles:
            profiles[name] = {
                "activeConfig": 0,
                "configs": [{"name": "Default", "slots": copy.deepcopy(_DEFAULT_SLOTS)}],
            }
        p = profiles[name]
        if "configs" not in p:
            p["configs"] = [{"name": "Default", "slots": copy.deepcopy(_DEFAULT_SLOTS)}]
            p.setdefault("activeConfig", 0)
        return p

    # ── public API ────────────────────────────────────────────────────────────

    @property
    def active_driver(self) -> str:
        with self._lock:
            return self._data.get("activeProfile", "Default")

    def get_profiles(self) -> list[str]:
        with self._lock:
            return list(self._data.get("profiles", {}).keys())

    def get_configs(self, driver: Optional[str] = None) -> list[dict]:
        """Return list of {name, slots} dicts for the given (or active) driver."""
        with self._lock:
            name = driver or self._data.get("activeProfile", "Default")
            return list(self._profile(name).get("configs", []))

    def get_active_config_idx(self, driver: Optional[str] = None) -> int:
        with self._lock:
            name = driver or self._data.get("activeProfile", "Default")
            profile = self._profile(name)
            configs = profile.get("configs", [])
            idx = profile.get("activeConfig", 0)
            return max(0, min(idx, max(0, len(configs) - 1)))

    def get_slot_configs(self, driver: Optional[str] = None) -> list:
        """Return slots for the active config of the given (or active) driver."""
        with self._lock:
            name = driver or self._data.get("activeProfile", "Default")
            profile = self._profile(name)
            configs = profile.get("configs", [])
            if not configs:
                return copy.deepcopy(_DEFAULT_SLOTS)
            idx = max(0, min(profile.get("activeConfig", 0), len(configs) - 1))
            return list(configs[idx].get("slots", _DEFAULT_SLOTS))

    def get_all_data(self) -> dict:
        # Deep copy: a shallow dict() would share the nested profiles/configs,
        # letting a caller mutate internal state outside the lock and bypass _save.
        with self._lock:
            return copy.deepcopy(self._data)

    def create_driver(self, name: str) -> bool:
        with self._lock:
            if not name or name in self._data.get("profiles", {}):
                return False
            self._data.setdefault("profiles", {})[name] = {
                "activeConfig": 0,
                "configs": [{"name": "Default", "slots": copy.deepcopy(_DEFAULT_SLOTS)}],
            }
            self._save(self._data)
        return True

    def delete_driver(self, name: str) -> bool:
        if name == "Default":
            return False
        with self._lock:
            profiles = self._data.get("profiles", {})
            if name not in profiles:
                return False
            del profiles[name]
            if self._data.get("activeProfile") == name:
                self._data["activeProfile"] = "Default"
            self._save(self._data)
        return True

    def add_config(self, driver: Optional[str], config_name: str, slots: list) -> bool:
        """Append a new named config. Returns False if already at MAX_CONFIGS."""
        with self._lock:
            name = driver or self._data.get("activeProfile", "Default")
            profile = self._profile(name)
            configs = profile.setdefault("configs", [])
            if len(configs) >= MAX_CONFIGS:
                return False
            configs.append({"name": config_name, "slots": slots})
            profile["activeConfig"] = len(configs) - 1
            self._save(self._data)
        return True

    def delete_config(self, driver: Optional[str], config_idx: int) -> bool:
        """Delete config at index. Fails if it is the only config."""
        with self._lock:
            name = driver or self._data.get("activeProfile", "Default")
            profile = self._profile(name)
            configs = profile.get("configs", [])
            if len(configs) <= 1 or config_idx < 0 or config_idx >= len(configs):
                return False
            configs.pop(config_idx)
            active = profile.get("activeConfig", 0)
            if active >= len(configs):
                profile["activeConfig"] = len(configs) - 1
            self._save(self._data)
        return True

    def rename_config(self, driver: Optional[str], config_idx: int, config_name: str) -> bool:
        with self._lock:
            name = driver or self._data.get("activeProfile", "Default")
            configs = self._profile(name).get("configs", [])
            if not config_name or config_idx < 0 or config_idx >= len(configs):
                return False
            configs[config_idx]["name"] = config_name
            self._save(self._data)
        return True

    def set_active_config(self, driver: Optional[str], config_idx: int) -> bool:
        with self._lock:
            name = driver or self._data.get("activeProfile", "Default")
            profile = self._profile(name)
            configs = profile.get("configs", [])
            if config_idx < 0 or config_idx >= len(configs):
                return False
            profile["activeConfig"] = config_idx
            self._save(self._data)
        return True

    def save_slot_configs(self, driver: Optional[str], slots: list) -> None:
        """Overwrite slots in the active config. Slots are stored as given (no
        key filtering), so any per-slot `style` value passes straight through."""
        with self._lock:
            slots = copy.deepcopy(slots)
            name = driver or self._data.get("activeProfile", "Default")
            profile = self._profile(name)
            configs = profile.setdefault("configs", [])
            idx = max(0, min(profile.get("activeConfig", 0), max(0, len(configs) - 1)))
            if not configs:
                configs.append({"name": "Default", "slots": slots})
                profile["activeConfig"] = 0
            else:
                configs[idx]["slots"] = slots
            self._save(self._data)

    # ── switch workflow ────────────────────────────────────────────────────────

    @property
    def approval_pending(self) -> bool:
        with self._lock:
            return self._pending_driver is not None

    def switch_driver(self, name: str) -> bool:
        with self._lock:
            if name not in self._data.get("profiles", {}):
                return False
            self._pending_driver = name
        if self._bus:
            self._bus.publish("event/driver_change_request", {"driver": name})
        return True

    def approve_switch(self) -> None:
        with self._lock:
            name = self._pending_driver
            if not name:
                return
            self._data["activeProfile"] = name
            self._save(self._data)
            self._pending_driver = None
        if self._bus:
            self._bus.publish("event/driver_change", {"driver": name})

    def cancel_switch(self) -> None:
        with self._lock:
            self._pending_driver = None

    def get_member_role(self, name: str) -> str:
        with self._lock:
            profiles = self._data.get("profiles", {})
            return profiles.get(name, {}).get("role", "driver")

    def set_member_role(self, name: str, role: str) -> None:
        with self._lock:
            profiles = self._data.setdefault("profiles", {})
            if name in profiles:
                profiles[name]["role"] = role
                self._save(self._data)

    def switch_profile_immediate(self, name: str) -> bool:
        with self._lock:
            if name not in self._data.get("profiles", {}):
                return False
            self._data["activeProfile"] = name
            self._save(self._data)
        if self._bus:
            self._bus.publish("event/driver_change", {"driver": name})
        return True
