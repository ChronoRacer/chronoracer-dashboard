from backend.dash.display_state import build_display_state
from backend.dash.modules import registry_for_qml, CYCLE_ORDER

SLOTS = [{"module": 1, "config": {"sensorKey": "obd_coolant_temp", "style": 2}},
         {"module": 7, "config": {}},
         {"module": 3, "config": {"sensorKeyA": "obd_rpm", "sensorKeyB": None}}]

def _ds(**kw):
    base = dict(driver="Milosz", config_index=0, config_name="Default", level=1, selected_section=-1, seq=5, ts=1.0,
                gauge_menu=[False]*3, ui={}, slots=SLOTS, available_profiles=["Milosz"], available_configs=["Default"],
                view="overview", verdict={"level": "calm", "text": "Wszystko w normie", "key": None}, takeover=None,
                night=False, module_registry=registry_for_qml(), cycle_order=CYCLE_ORDER)
    base.update(kw); return build_display_state(**base)

def test_legacy_keys_present_and_panels_length_3():
    d = _ds()
    for k in ("driver","configIndex","configName","level","selectedSection","seq","ts","gaugeMenu","ui","panels","panelNames","panelSensors","slots","availableProfiles","availableConfigs"):
        assert k in d
    assert d["panels"] == [1, 7, 3] and d["panelNames"] == ["nadzor", "wyscig", "dwa"]
    assert d["panelSensors"] == ["obd_coolant_temp", None, ["obd_rpm", None]]

def test_new_keys():
    d = _ds(takeover={"id": "f1", "kind": "pit", "text": "Box", "state": "pending"})
    assert d["mode"] == "console" and d["view"] == "overview" and d["night"] is False
    assert d["verdict"]["text"] == "Wszystko w normie" and d["takeover"]["state"] == "pending"
    assert d["cycleOrder"] == [1,2,3,4,5,6,7] and d["moduleRegistry"][1]["name"] == "jeden"
    assert d["slots"][0]["config"]["style"] == 2 and d["slots"][0]["moduleName"] == "nadzor"

def test_empty_slots_give_empty_panels():
    d = _ds(slots=[]); assert d["panels"] == [] and d["slots"] == []
