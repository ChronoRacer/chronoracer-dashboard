#!/usr/bin/env python3
"""One-off: rewrite old channel keys to the new names (backend/channels/
definitions.py RENAMES) in code, QML, tests and docs. Whole-word matches only,
so obd_status / obd_logs / obd/raw are untouched. Run from the repo root."""
import pathlib, re, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from backend.channels.definitions import RENAMES  # noqa: E402

SKIP_DIRS = {"venv", ".git", "__pycache__", "obd_logs", "superpowers", "node_modules", "fixtures", ".superpowers"}
SKIP_FILES = {"definitions.py", "rename_channels.py", "driver_profiles.json", "sensor_profiles.json",
              "test_channel_definitions.py", "test_profile_migration_v3.py",
              "test_driver_profiles_migration.py", "car_limits.json"}
EXT = {".py", ".qml", ".json", ".md", ".js", ".html"}
pat = re.compile(r"(?<![A-Za-z0-9_])(" + "|".join(sorted(map(re.escape, RENAMES), key=len, reverse=True)) + r")(?![A-Za-z0-9_])")

changed = 0
for p in pathlib.Path(".").rglob("*"):
    if p.suffix not in EXT or p.name in SKIP_FILES or SKIP_DIRS & set(p.parts):
        continue
    s = p.read_text(encoding="utf-8")
    t = pat.sub(lambda m: RENAMES[m.group(1)], s)
    if t != s:
        p.write_text(t, encoding="utf-8"); changed += 1; print("rewrote", p)
print(f"{changed} files")
