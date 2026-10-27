"""
Car-side UI settings (currently just night mode) persisted to ui_settings.json
in the state directory next to the other runtime JSON files (race_config.json,
driver_profiles.json, ...; backend/app/state_dir.py). Device-local, not in git.
"""

import json
import os
import logging

log = logging.getLogger(__name__)

# Default file, relative to the CWD; main() passes the one in the state directory.
UI_SETTINGS_FILE = "ui_settings.json"

_DEFAULTS = {"night": False}


def load_ui_settings(path: str = UI_SETTINGS_FILE) -> dict:
    if not os.path.exists(path):
        return dict(_DEFAULTS)
    try:
        with open(path) as f:
            data = json.load(f)
    except (ValueError, OSError):
        return dict(_DEFAULTS)
    if not isinstance(data, dict):
        return dict(_DEFAULTS)
    out = dict(_DEFAULTS)
    out.update({k: data[k] for k in _DEFAULTS if k in data})
    out["night"] = bool(out["night"])
    return out


def save_ui_settings(settings: dict, path: str = UI_SETTINGS_FILE) -> None:
    # Atomic write: dump to a temp file then os.replace, so a concurrent
    # reader never observes a half-written, unparseable ui_settings.json.
    data = dict(_DEFAULTS)
    data.update({k: settings[k] for k in _DEFAULTS if k in (settings or {})})
    try:
        tmp = path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(data, f, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except OSError as e:
        log.warning("[ui_settings] save error: %s", e)
