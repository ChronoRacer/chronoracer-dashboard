"""
state/ — the one directory for the app's state files:
driver profiles, the driver's car choice, threshold edits and launch options. Device state, not in git (.gitignore: state/).
config.STATE_DIR names it (relative to the repo root, or absolute).

Shipped configuration edited by people lives elsewhere: cars/ (car profiles).

Until 2026-10-20 these files lay loose in the repo root. prepare_state_dir()
moves what it finds there on the first start after the change, so a device
keeps its profiles across the update.
"""
import glob
import os
import shutil
import logging

log = logging.getLogger(__name__)

# Every runtime JSON the app reads or writes, by basename.
STATE_FILES = (
    "driver_profiles.json",   # backend/dash/driver_manager.py
    "car_limits.json",        # backend/cars/profile.py
    "car_selection.json",     # backend/cars/selection.py
    "ui_settings.json",       # backend/dash/ui_settings.py
    "app_options.json",       # backend/app/options.py
    "sensor_profiles.json",   # retired; migrated once by backend/channels/registry.py
)

# Backups and leftovers the app made next to those files.
_LEGACY_GLOBS = (
    "driver_profiles.json.pre-v*", "driver_profiles.json.bak*",
    "race_config.json", "timer_state.json",            # retired 2026-10-28 with the RaceInfo module
    "inbox.json",                                      # retired 2026-11-24 with the old flag and its inbox
    "sensor_profiles.json.migrated", "sensor_profiles.json.bak*",
)


def prepare_state_dir(root: str, state_dir: str) -> str:
    """Make sure the state directory exists and return its absolute path.
    Loose state files still in `root` are moved into it, never over a file
    already there (that one is left in place for a human to look at)."""
    path = os.path.join(root, state_dir)
    os.makedirs(path, exist_ok=True)
    candidates = [os.path.join(root, n) for n in STATE_FILES]
    for pattern in _LEGACY_GLOBS:
        candidates.extend(glob.glob(os.path.join(root, pattern)))
    for src in candidates:
        dst = os.path.join(path, os.path.basename(src))
        if not os.path.isfile(src) or os.path.exists(dst):
            continue
        try:
            shutil.move(src, dst)
            log.info(f"[state] moved {os.path.basename(src)} → {state_dir}/")
        except OSError as e:
            log.info(f"[state] could not move {os.path.basename(src)}: {e}")
    return path


def state_path(state_dir: str, name: str) -> str:
    return os.path.join(state_dir, name)
