import pathlib
import pytest
from backend.dash import modules as M

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]

def test_registry_has_eight_modules_in_cycle_order():
    assert [m["id"] for m in M.MODULES] == [1, 2, 3, 4, 5, 6, 7, 8]
    assert M.CYCLE_ORDER == [1, 2, 3, 4, 5, 6, 7, 8]
    assert [m["name"] for m in M.MODULES] == ["nadzor", "jeden", "dwa", "cztery", "szesc", "opony", "wyscig", "mapa"]

def test_styles_per_module():
    assert {m["id"]: m["styles"] for m in M.MODULES} == {1: 2, 2: 3, 3: 2, 4: 1, 5: 2, 6: 1, 7: 1, 8: 1}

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
    assert r[0] == {"id": 1, "name": "nadzor", "label": "Nadzór", "styles": 2, "file": "console/modules/Nadzor.qml"}


def test_registry_labels_are_polish_display_names():
    # ModuleMenu's title ("kanał dla modułu <label>", fix round 1) reads
    # this — a fresh QML module list, not the bare `name` identifier.
    assert [m["label"] for m in M.MODULES] == [
        "Nadzór", "Jeden kanał", "Dwa kanały", "Cztery kanały",
        "Sześć kanałów", "Opony", "Wyścig", "Mapa",
    ]


def test_registry_file_points_at_new_console_modules():
    assert [m["file"] for m in M.MODULES] == [
        "console/modules/Nadzor.qml", "console/modules/Jeden.qml", "console/modules/Dwa.qml",
        "console/modules/Cztery.qml", "console/modules/Szesc.qml", "console/modules/Opony.qml",
        "console/modules/Wyscig.qml", "map_slot.qml",
    ]


def test_registry_files_exist_on_disk():
    # `file` is frontend/-relative (SlotHost.qml lives in frontend/console/ and strips
    # the leading "console/" itself — see SlotHost.qml — but the registry
    # value is always meant to resolve under frontend/).
    for m in M.MODULES:
        assert (REPO_ROOT / "frontend" / m["file"]).is_file(), m["file"]


def test_legacy_files_still_referenced_for_production_safety():
    # legacyFile is what main.py._apply_profile actually sets on the
    # DashContent.qml loaders (frontend/DashWindow.qml is still the production
    # dash) — changing `file` to the new console path must never touch it.
    assert [m["legacyFile"] for m in M.MODULES] == [
        "single_gauge.qml", "single_gauge_v2.qml", "two_slot.qml",
        "four_gauges.qml", "six_data.qml", "tire_pressure.qml", "race_info.qml", "map_slot.qml",
    ]


@pytest.mark.parametrize("name,expected_id", [
    ("single_gauge.qml", 1), ("QML/LiveChart.qml", 1),
    ("single_gauge_v2.qml", 2), ("two_slot.qml", 3), ("four_gauges.qml", 4),
    ("six_data.qml", 5), ("temp_bars.qml", 5),
    ("tire_pressure.qml", 6), ("race_info.qml", 7),
])
def test_legacy_file_to_id_covers_every_historical_name(name, expected_id):
    assert M.module_id_for_file(name) == expected_id
