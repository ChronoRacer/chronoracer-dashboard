"""Test-drive setup (2026-10-07): every sensor sample of a session to CSV, a
map slot module, room for 8 layouts per profile."""
import csv

from backend.data_bus.telemetry_bus import TelemetryBus


def test_raw_recorder_writes_every_sample_name_timestamp_value(tmp_path):
    from backend.recording.raw_sample_recorder import RawSampleRecorder
    from backend.sessions.model import SessionInfo
    bus = TelemetryBus()
    # first reading of the clock names the session's file, the rest stamp samples
    rec = RawSampleRecorder(bus, str(tmp_path), clock=iter([0.0, 1.5, 1.6, 1.7]).__next__)
    rec.start()
    rec.begin(SessionInfo(kind="drive", car="corolla_hev"))
    bus.publish("sensor/rpm", 900.0)
    bus.publish("sensor/rpm", 900.0)            # unchanged values are kept too
    bus.publish("event/gps_fix", {"fix": True}) # not a sensor
    bus.publish("sensor/coolant_temp", 61.0)
    rec.end()
    rec.stop()
    path, = tmp_path.glob("sesja_*_drive.csv")
    rows = list(csv.reader(open(path)))
    assert rows == [["sensor", "timestamp", "value"], ["rpm", "1.500", "900.0"],
                    ["rpm", "1.600", "900.0"], ["coolant_temp", "1.700", "61.0"]]


def test_map_is_a_slot_module():
    from backend.dash.modules import module_by_id
    m = module_by_id(8)
    assert (m["name"], m["file"]) == ("mapa", "modules/MapSlot.qml")


def test_a_profile_holds_eight_layouts(tmp_repo):
    from backend.dash.driver_manager import DriverManager, MAX_CONFIGS
    from backend.controls.controls import MAX_LAYOUTS
    assert MAX_CONFIGS == MAX_LAYOUTS == 8
    dm = DriverManager(TelemetryBus())
    slots = dm.get_slot_configs()
    assert all(dm.add_config(None, f"L{i}", slots) for i in range(8 - len(dm.get_configs())))
    assert not dm.add_config(None, "one too many", slots)


def test_map_slot_loads_and_follows_the_car(qapp, tmp_repo):
    from tests.viewmodels.test_dash_slot_restore_qml import _load
    gauges, d = _load(qapp, tmp_repo, "modules/MapSlot.qml", [{}] * 3)
    gps = d.gps
    gps._currentLat, gps._currentLon = 51.1222, 16.9878
    gps.currentLatChanged.emit(); gps.currentLonChanged.emit()
    qapp.processEvents()
    from PySide6.QtCore import QObject
    assert "51.12220, 16.98780" in gauges[0].findChild(QObject, "mapInfo").property("text")
