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

def test_legacy_indices_are_remapped(tmp_repo):
    m = _mgr(tmp_repo)
    slots = m.get_slot_configs("LEGACY_CHECK")
    assert slots[0]["module"] == 1                                           # LiveChart → nadzor
    assert slots[1]["module"] == 5                                           # temp_bars → szesc
    assert slots[2]["module"] == 3 and slots[2]["config"]["sensorKeyA"] == "rpm"

def test_numeric_sensors_become_keys(tmp_repo):
    m = _mgr(tmp_repo)
    sensors = m.get_slot_configs("LEGACY_CHECK")[1]["config"]["sensors"]
    assert all(isinstance(s, str) for s in sensors) and len(sensors) == 6

def test_default_profile_after_migration_uses_new_ids(tmp_repo):
    m = _mgr(tmp_repo)
    # the v1 centre panel was the retired race-info module: it becomes module 1
    assert [s["module"] for s in m.get_slot_configs("Default")] == [1, 1, 4]

def test_migration_is_idempotent(tmp_repo):
    _mgr(tmp_repo)
    before = (tmp_repo / "driver_profiles.json").read_text()
    from backend.dash.driver_manager import DriverManager
    DriverManager()
    assert (tmp_repo / "driver_profiles.json").read_text() == before

def test_save_slot_configs_stores_a_config_as_given(tmp_repo):
    m = _mgr(tmp_repo)
    config = {"sensorKey": "obd_rpm", "a key the manager does not know": 3}
    m.save_slot_configs("Default", [{"module": 2, "config": config}] * 3)
    assert m.get_slot_configs("Default")[0]["config"] == config

def test_save_slot_configs_survives_reload(tmp_repo):
    m = _mgr(tmp_repo)
    m.save_slot_configs("Default", [{"module": 1, "config": {"sensorKey": "obd_intake_temp"}}] * 3)
    from backend.dash.driver_manager import DriverManager
    assert DriverManager().get_slot_configs("Default")[0]["config"] == {"sensorKey": "obd_intake_temp"}

def test_new_file_is_created_at_current_version(tmp_repo):
    from backend.dash.driver_manager import DriverManager, _DEFAULT_SLOTS
    DriverManager()
    data = json.loads((tmp_repo / "driver_profiles.json").read_text())
    assert data["version"] == 3
    assert [s["module"] for s in _DEFAULT_SLOTS] == [1, 2, 4]


# If the pre-v2 backup copy can't be written, the destructive on-disk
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
    # the v1 centre panel was the retired race-info module: it becomes module 1
    assert [s["module"] for s in m.get_slot_configs("Default")] == [1, 1, 4]


def test_profiles_file_path_can_be_given_and_backups_sit_next_to_it(tmp_repo):
    p = tmp_repo / "state" / "driver_profiles.json"
    p.parent.mkdir()
    shutil.copy(FIX, p)
    from backend.dash.driver_manager import PROFILE_VERSION, DriverManager
    DriverManager(path=str(p))
    assert json.loads(p.read_text())["version"] == PROFILE_VERSION
    assert (tmp_repo / "state" / "driver_profiles.json.pre-v2").exists()
    assert not (tmp_repo / "driver_profiles.json").exists()
