import json
import shutil
import pathlib
FIX = pathlib.Path(__file__).parents[1] / "fixtures" / "driver_profiles_v1.json"

def _mgr(tmp_repo):
    shutil.copy(FIX, tmp_repo / "driver_profiles.json")
    from backend.dash.driver_manager import DriverManager
    return DriverManager()

def test_v1_file_migrates_to_current_version_with_backup(tmp_repo):
    _mgr(tmp_repo)
    data = json.loads((tmp_repo / "driver_profiles.json").read_text())
    assert data["version"] == 3                        # v1 → v2 → v3 in one load
    assert (tmp_repo / "driver_profiles.json.pre-v2").exists()

def test_legacy_indices_are_remapped_with_style(tmp_repo):
    m = _mgr(tmp_repo)
    slots = m.get_slot_configs("LEGACY_CHECK")
    assert slots[0]["module"] == 1 and slots[0]["config"]["style"] == 2      # LiveChart → nadzor styl 2
    assert slots[1]["module"] == 5 and slots[1]["config"]["style"] == 2      # temp_bars → szesc styl 2
    assert slots[2]["module"] == 3 and slots[2]["config"]["sensorKeyA"] == "rpm"

def test_numeric_sensors_become_keys(tmp_repo):
    m = _mgr(tmp_repo)
    sensors = m.get_slot_configs("LEGACY_CHECK")[1]["config"]["sensors"]
    assert all(isinstance(s, str) for s in sensors) and len(sensors) == 6

def test_default_profile_after_migration_uses_new_ids(tmp_repo):
    m = _mgr(tmp_repo)
    # the v1 centre panel was the retired race-info module: it becomes Nadzór
    assert [s["module"] for s in m.get_slot_configs("Default")] == [1, 1, 4]

def test_migration_is_idempotent(tmp_repo):
    _mgr(tmp_repo)
    before = (tmp_repo / "driver_profiles.json").read_text()
    from backend.dash.driver_manager import DriverManager
    DriverManager()
    assert (tmp_repo / "driver_profiles.json").read_text() == before

def test_save_slot_configs_keeps_style(tmp_repo):
    m = _mgr(tmp_repo)
    m.save_slot_configs("Default", [{"module": 2, "config": {"sensorKey": "obd_rpm", "style": 3}}] * 3)
    assert m.get_slot_configs("Default")[0]["config"]["style"] == 3

def test_save_slot_configs_keeps_window(tmp_repo):
    # Task 4 added the Nadzór chart-window config key; Task 8's
    # _capture_current_slots/_restore_sensor_keys round-trip it the same
    # way they do `style` — this is the on-disk persistence layer both sit
    # on top of (main.py's Qt-glue is exercised by the render harness, not
    # pytest).
    m = _mgr(tmp_repo)
    m.save_slot_configs("Default", [{"module": 1, "config": {"sensorKey": "obd_coolant_temp",
                                                              "style": 2, "window": 3600}}] * 3)
    cfg = m.get_slot_configs("Default")[0]["config"]
    assert cfg["style"] == 2 and cfg["window"] == 3600

def test_save_slot_configs_survives_reload(tmp_repo):
    # A *second* DriverManager instance (a fresh process reading the same
    # driver_profiles.json, e.g. after a restart) must see the same style +
    # window a prior instance saved — the actual "capture, then restore"
    # round trip main.py's _apply_profile/_restore_sensor_keys rely on.
    m = _mgr(tmp_repo)
    m.save_slot_configs("Default", [{"module": 1, "config": {"sensorKey": "obd_intake_temp",
                                                              "style": 2, "window": 300}}] * 3)
    from backend.dash.driver_manager import DriverManager
    reloaded = DriverManager().get_slot_configs("Default")[0]["config"]
    assert reloaded["sensorKey"] == "obd_intake_temp"
    assert reloaded["style"] == 2
    assert reloaded["window"] == 300

def test_new_file_is_created_at_current_version(tmp_repo):
    from backend.dash.driver_manager import DriverManager, _DEFAULT_SLOTS
    DriverManager()
    data = json.loads((tmp_repo / "driver_profiles.json").read_text())
    assert data["version"] == 3
    assert [s["module"] for s in _DEFAULT_SLOTS] == [1, 2, 4]


# M2: if the pre-v2 backup copy can't be written, the destructive on-disk
# migration must not run either — the live driver_profiles.json is the
# only copy of the current layout until the backup exists.

def test_backup_failure_skips_on_disk_migration(tmp_repo, monkeypatch):
    shutil.copy(FIX, tmp_repo / "driver_profiles.json")
    before = (tmp_repo / "driver_profiles.json").read_text()

    def _raise(*a, **kw):
        raise OSError("disk full")
    monkeypatch.setattr("backend.dash.driver_manager.shutil.copyfile", _raise)

    from backend.dash.driver_manager import DriverManager
    m = DriverManager()

    # On-disk file is untouched: no backup file, and the original bytes
    # (still v1, un-migrated) are exactly what's on disk.
    assert not (tmp_repo / "driver_profiles.json.pre-v2").exists()
    assert (tmp_repo / "driver_profiles.json").read_text() == before

    # In-memory data is migrated for this session, and flagged as such.
    assert m._migrated_in_memory is True
    # the v1 centre panel was the retired race-info module: it becomes Nadzór
    assert [s["module"] for s in m.get_slot_configs("Default")] == [1, 1, 4]


def test_profiles_file_path_can_be_given_and_backups_sit_next_to_it(tmp_repo):
    p = tmp_repo / "state" / "driver_profiles.json"
    p.parent.mkdir()
    shutil.copy(FIX, p)
    from backend.dash.driver_manager import DriverManager
    m = DriverManager(path=str(p))
    assert json.loads(p.read_text())["version"] == m.load_version()
    assert (tmp_repo / "state" / "driver_profiles.json.pre-v2").exists()
    assert not (tmp_repo / "driver_profiles.json").exists()
