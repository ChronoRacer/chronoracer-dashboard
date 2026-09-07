"""
Car-side UI settings (currently just night mode) persisted to ui_settings.json
next to the other runtime JSON files (race_config.json, driver_profiles.json,
...). Device-local, not committed — see .gitignore.
"""

import json
import os

UI_SETTINGS_FILE = "ui_settings.json"

_DEFAULTS = {"night": False}


def load_ui_settings() -> dict:
    if not os.path.exists(UI_SETTINGS_FILE):
        return dict(_DEFAULTS)
    try:
        with open(UI_SETTINGS_FILE) as f:
            data = json.load(f)
    except (ValueError, OSError):
        return dict(_DEFAULTS)
    if not isinstance(data, dict):
        return dict(_DEFAULTS)
    out = dict(_DEFAULTS)
    out.update({k: data[k] for k in _DEFAULTS if k in data})
    out["night"] = bool(out["night"])
    return out


def save_ui_settings(settings: dict) -> None:
    # Atomic write: dump to a temp file then os.replace, so a concurrent
    # reader never observes a half-written, unparseable ui_settings.json.
    data = dict(_DEFAULTS)
    data.update({k: settings[k] for k in _DEFAULTS if k in (settings or {})})
    try:
        tmp = UI_SETTINGS_FILE + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, UI_SETTINGS_FILE)
    except OSError as e:
        print("[ui_settings] save error:", e)
