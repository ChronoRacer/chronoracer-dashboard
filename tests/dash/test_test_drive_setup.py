"""Test-drive setup (2026-10-07): a map slot module, room for 8 layouts per
profile."""


def test_map_is_a_slot_module():
    from backend.dash.modules import module_by_id
    m = module_by_id(8)
    assert (m["name"], m["file"]) == ("mapa", "modules/MapSlot.qml")


def test_a_profile_holds_eight_layouts(tmp_repo):
    from backend.dash.driver_manager import DriverManager, MAX_CONFIGS
    assert MAX_CONFIGS == 8
    dm = DriverManager()
    slots = dm.get_slot_configs()
    assert all(dm.add_config(None, f"L{i}", slots) for i in range(8 - len(dm.get_configs())))
    assert not dm.add_config(None, "one too many", slots)


def test_map_slot_loads_and_follows_the_car(qapp, tmp_repo):
    from tests.dash.viewmodels.test_dash_slot_restore_qml import _load
    gauges, d = _load(qapp, tmp_repo, "modules/MapSlot.qml", [{}] * 3)
    gps = d.gps
    gps._currentLat, gps._currentLon = 51.1222, 16.9878
    gps.currentLatChanged.emit(); gps.currentLonChanged.emit()
    qapp.processEvents()
    from PySide6.QtCore import QObject
    assert "51.12220, 16.98780" in gauges[0].findChild(QObject, "mapInfo").property("text")
