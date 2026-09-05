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
import threading
from typing import Any, Optional

from services.telemetry_bus import TelemetryBus

DRIVER_PROFILES_FILE = "driver_profiles.json"

_DEFAULT_SLOTS = [
    {"module": 0, "config": {"sensorKey": "obd_coolant_temp"}},   # left = coolant gauge (OBD)
    {"module": 5, "config": {}},   # centre = race_info (shows race position) by default
    {"module": 6, "config": {"sensors": [                         # right = 4 OBD dials
        "obd_rpm", "obd_throttle_pos", "obd_coolant_temp", "obd_intake_temp"]}},
]

_DEFAULT_DATA: dict[str, Any] = {
    "profiles": {
        "Default": {
            "activeConfig": 0,
            "configs": [{"name": "Default", "slots": _DEFAULT_SLOTS}],
        }
    },
    "activeProfile": "Default",
}

MAX_CONFIGS = 5


class DriverManager:
    def __init__(self, bus: TelemetryBus):
        self._bus = bus
        self._lock = threading.RLock()
        self._data = self._load()
        self._pending_driver: Optional[str] = None

    # ── persistence ───────────────────────────────────────────────────────────

    def _load(self) -> dict:
        if not os.path.exists(DRIVER_PROFILES_FILE):
            self._save(_DEFAULT_DATA)
            return copy.deepcopy(_DEFAULT_DATA)
        try:
            with open(DRIVER_PROFILES_FILE, "r") as f:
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
            if changed:
                self._save(data)
            return data
        except Exception as e:
            print(f"[DriverManager] load error: {e}")
            return copy.deepcopy(_DEFAULT_DATA)

    def _save(self, data: dict) -> None:
        try:
            with open(DRIVER_PROFILES_FILE, "w") as f:
                json.dump(data, f, indent=4)
        except Exception as e:
            print(f"[DriverManager] save error: {e}")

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
        """Overwrite slots in the active config."""
        with self._lock:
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
        self._bus.publish("event/driver_change", {"driver": name})
        return True
