"""
state/ — one directory for every file the app writes while it runs (driver
profiles, limits, race config, timers, inbox...). Before 2026-10-20 they lay
loose in the repo root; the first start after the change moves them.
"""
import json

from backend.app.state_dir import STATE_FILES, prepare_state_dir


def test_creates_the_directory_and_returns_its_path(tmp_path):
    p = prepare_state_dir(str(tmp_path), "state")
    assert p == str(tmp_path / "state")
    assert (tmp_path / "state").is_dir()


def test_moves_loose_runtime_files_and_their_backups_out_of_root(tmp_path):
    loose = ["driver_profiles.json", "driver_profiles.json.pre-v3", "timer_state.json",
             "sensor_profiles.json.migrated", "car_selection.json"]
    for n in loose:
        (tmp_path / n).write_text("{}")
    (tmp_path / "config.py").write_text("")       # code is not state
    prepare_state_dir(str(tmp_path), "state")
    for n in loose:
        assert not (tmp_path / n).exists(), n
        assert (tmp_path / "state" / n).is_file(), n
    assert (tmp_path / "config.py").exists()


def test_never_overwrites_a_file_already_in_state(tmp_path):
    (tmp_path / "state").mkdir()
    (tmp_path / "state" / "driver_profiles.json").write_text('{"new": 1}')
    (tmp_path / "driver_profiles.json").write_text('{"old": 1}')
    prepare_state_dir(str(tmp_path), "state")
    assert json.loads((tmp_path / "state" / "driver_profiles.json").read_text()) == {"new": 1}
    assert (tmp_path / "driver_profiles.json").exists()   # left for a human to look at


def test_is_idempotent(tmp_path):
    (tmp_path / "inbox.json").write_text("[]")
    prepare_state_dir(str(tmp_path), "state")
    prepare_state_dir(str(tmp_path), "state")
    assert (tmp_path / "state" / "inbox.json").read_text() == "[]"


def test_absolute_state_dir_is_used_as_is(tmp_path):
    target = tmp_path / "elsewhere" / "st"
    assert prepare_state_dir(str(tmp_path), str(target)) == str(target)
    assert target.is_dir()


def test_every_runtime_json_the_app_writes_is_listed():
    assert {"driver_profiles.json", "car_limits.json", "car_selection.json", "race_config.json",
            "ui_settings.json", "timer_state.json", "inbox.json", "sensor_profiles.json"} <= set(STATE_FILES)
