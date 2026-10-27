"""The module menu (channel picker) is one component, frontend/dash/modules/
ChannelPicker.qml: every slot module shows it when its menu opens, moves its
cursor with ↑↓ through the dash's buttonPressed and mirrors the cursor to
the pit wall. Offscreen, real modules, real DashViewModel."""
import pathlib
import re

import pytest
from PySide6.QtCore import QObject

from backend.viewmodels.levels import LEVEL_SECTION
from tests.viewmodels.test_dash_slot_restore_qml import _js, _load

MODULES = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "dash" / "modules"
BRAND = "#E10600"      # the red bar of the menu header: drawn in one file only


def _open_menu(d, qapp, section=0):
    d._dashboardLevel = LEVEL_SECTION
    d.selectedSection = section
    d.handle_button("OK")
    if not d.gaugeMenuActive[section]:
        # A module with one style and no positions (Opony) gets no menu from
        # the dash (ruling 2026-09-12); open it directly to see its picker.
        d._gaugeMenuActive[section] = True
        d.gaugeMenuActiveChanged.emit()
    qapp.processEvents()
    assert d.gaugeMenuActive[section] is True


def _picker(item):
    return item.findChild(QObject, "channelPicker")


@pytest.mark.parametrize("module,cfg", [
    ("modules/SingleGauge.qml", {"sensorKey": "rpm"}),
    ("modules/SingleGaugeV2.qml", {"sensorKey": "rpm"}),
    ("modules/TwoSlot.qml", {"sensorKeyA": "rpm", "sensorKeyB": "speed"}),
    ("modules/FourGauges.qml", {"sensors": ["rpm", "speed", "oil_temp", "coolant_temp"]}),
    ("modules/SixData.qml", {"sensors": ["rpm", "speed", "oil_temp", "coolant_temp", "intake_temp", "fuel_litres"]}),
    ("modules/TirePressure.qml", {}),
])
def test_every_module_menu_is_the_shared_picker(qapp, tmp_repo, module, cfg):
    gauges, d = _load(qapp, tmp_repo, module, [cfg] * 3)
    picker = _picker(gauges[0])
    assert picker is not None, "no ChannelPicker in the module"
    assert picker.property("visible") is False
    _open_menu(d, qapp)
    assert picker.property("visible") is True


@pytest.mark.parametrize("module", ["modules/SingleGauge.qml", "modules/SingleGaugeV2.qml"])
def test_down_moves_the_cursor_and_the_pit_wall_sees_it(qapp, tmp_repo, module):
    gauges, d = _load(qapp, tmp_repo, module, [{"sensorKey": "rpm"}] * 3)
    _open_menu(d, qapp)
    before = gauges[0].property("selectedProfileIndex")
    d.handle_button("Down")
    qapp.processEvents()
    assert gauges[0].property("selectedProfileIndex") == before + 1
    assert _picker(gauges[0]).property("currentIndex") == before + 1
    assert d._ui_state["slot0"]["index"] == before + 1


def test_four_gauges_cells_and_cursor_follow_the_keys(qapp, tmp_repo):
    sensors = ["rpm", "speed", "oil_temp", "coolant_temp"]
    gauges, d = _load(qapp, tmp_repo, "modules/FourGauges.qml", [{"sensors": sensors}] * 3)
    _open_menu(d, qapp)
    d.handle_button("Right")
    qapp.processEvents()
    assert gauges[0].property("menuCellIndex") == 1
    d.handle_button("Down")
    qapp.processEvents()
    keys = [p["key"] for p in _js(gauges[0].property("sensorProfilesList"))]
    assert list(_js(gauges[0].property("selectedSensors")))[1] == keys[keys.index("speed") + 1]
    assert d._ui_state["slot0"]["cell"] == 1


def test_six_data_rows_are_the_six_channels(qapp, tmp_repo):
    sensors = ["rpm", "speed", "oil_temp", "coolant_temp", "intake_temp", "fuel_litres"]
    gauges, d = _load(qapp, tmp_repo, "modules/SixData.qml", [{"sensors": sensors}] * 3)
    _open_menu(d, qapp)
    rows = _js(_picker(gauges[0]).property("items"))
    assert [r["key"] for r in rows] == sensors
    d.handle_button("Down")
    qapp.processEvents()
    assert _picker(gauges[0]).property("currentIndex") == 1


def test_only_the_picker_draws_the_menu_chrome():
    owners = sorted(p.name for p in MODULES.glob("*.qml") if re.search(BRAND, p.read_text(), re.I))
    assert owners == ["ChannelPicker.qml"]
