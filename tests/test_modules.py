import pytest
from backend import modules as M

def test_registry_has_seven_modules_in_cycle_order():
    assert [m["id"] for m in M.MODULES] == [1, 2, 3, 4, 5, 6, 7]
    assert M.CYCLE_ORDER == [1, 2, 3, 4, 5, 6, 7]
    assert [m["name"] for m in M.MODULES] == ["nadzor", "jeden", "dwa", "cztery", "szesc", "opony", "wyscig"]

def test_styles_per_module():
    assert {m["id"]: m["styles"] for m in M.MODULES} == {1: 2, 2: 3, 3: 2, 4: 1, 5: 2, 6: 1, 7: 1}

def test_config_kind():
    assert M.module_by_id(1)["configKind"] == "single"
    assert M.module_by_id(3)["configKind"] == "pair"
    assert M.module_by_id(4)["configKind"] == "multi4"
    assert M.module_by_id(5)["configKind"] == "multi6"
    assert M.module_by_id(6)["configKind"] == "none"
    assert M.module_by_id(7)["configKind"] == "none"

@pytest.mark.parametrize("old,new", [(0,(1,1)),(4,(1,2)),(7,(2,1)),(8,(3,1)),(6,(4,1)),(3,(5,1)),(2,(5,2)),(1,(6,1)),(5,(7,1))])
def test_migrate_legacy_slot(old, new):
    assert M.migrate_legacy_slot(old) == new

def test_migrate_unknown_index_falls_back_to_module_1():
    assert M.migrate_legacy_slot(42) == (1, 1)

def test_module_id_for_file_accepts_legacy_names():
    assert M.module_id_for_file("temp_bars.qml") == 5
    assert M.module_id_for_file("LiveChart.qml") == 1
    assert M.module_id_for_file("race_info.qml") == 7
    assert M.module_id_for_file("nope.qml") == 0

def test_registry_for_qml_is_plain_dicts():
    r = M.registry_for_qml()
    assert r[0] == {"id": 1, "name": "nadzor", "styles": 2, "file": M.module_by_id(1)["file"]}
