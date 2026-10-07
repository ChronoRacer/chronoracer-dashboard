"""Rejestr modułów slotów: jedna tablica zamiast czterech zduplikowanych list."""

MODULES = [
    {"id": 1, "name": "nadzor", "label": "Nadzór",        "file": "console/modules/Nadzor.qml", "legacyFile": "single_gauge.qml",    "styles": 2, "configKind": "single"},
    {"id": 2, "name": "jeden",  "label": "Jeden kanał",   "file": "console/modules/Jeden.qml",  "legacyFile": "single_gauge_v2.qml", "styles": 3, "configKind": "single"},
    {"id": 3, "name": "dwa",    "label": "Dwa kanały",    "file": "console/modules/Dwa.qml",    "legacyFile": "two_slot.qml",        "styles": 2, "configKind": "pair"},
    {"id": 4, "name": "cztery", "label": "Cztery kanały", "file": "console/modules/Cztery.qml", "legacyFile": "four_gauges.qml",     "styles": 1, "configKind": "multi4"},
    {"id": 5, "name": "szesc",  "label": "Sześć kanałów", "file": "console/modules/Szesc.qml",  "legacyFile": "six_data.qml",        "styles": 2, "configKind": "multi6"},
    {"id": 6, "name": "opony",  "label": "Opony",         "file": "console/modules/Opony.qml",  "legacyFile": "tire_pressure.qml",   "styles": 1, "configKind": "none"},
    {"id": 7, "name": "wyscig", "label": "Wyścig",        "file": "console/modules/Wyscig.qml", "legacyFile": "race_info.qml",       "styles": 1, "configKind": "none"},
    # Map with the car's live GPS position (legacy dash only; the console UI has no map module).
    {"id": 8, "name": "mapa",   "label": "Mapa",          "file": "map_slot.qml",               "legacyFile": "map_slot.qml",        "styles": 1, "configKind": "none"},
]
CYCLE_ORDER = [m["id"] for m in MODULES]

_LEGACY = {0: (1, 1), 4: (1, 2), 7: (2, 1), 8: (3, 1), 6: (4, 1), 3: (5, 1), 2: (5, 2), 1: (6, 1), 5: (7, 1)}
# Every historical filename that has ever named a module slot, keyed to the
# new 1-7 id — module_id_for_file() also matches m["file"]/m["legacyFile"]
# directly, so most of these are redundant with `legacyFile` today, but this
# table is the one place that stays correct if `legacyFile` is ever dropped
# (Task 12) or a name is reused across two historical schemes.
LEGACY_FILE_TO_ID = {
    "single_gauge.qml": 1, "QML/LiveChart.qml": 1, "LiveChart.qml": 1,
    "single_gauge_v2.qml": 2,
    "two_slot.qml": 3,
    "four_gauges.qml": 4,
    "six_data.qml": 5, "temp_bars.qml": 5,
    "tire_pressure.qml": 6,
    "race_info.qml": 7,
}
# How many positions a module's menu lists on level 2 (pozycja), by
# configKind — "none" means the module's channels are fixed and there is
# nothing to assign. Nadzór adds one more row on top of this in style 2
# (the "okno" trace-window row), which only the module itself can know;
# everything Python decides from this table (whether a menu exists at all)
# depends on zero-vs-nonzero, which the style can never change.
CONFIG_KIND_POSITIONS = {"single": 1, "pair": 2, "multi4": 4, "multi6": 6, "none": 0}

_BY_ID = {m["id"]: m for m in MODULES}


def module_by_id(mid: int) -> dict:
    return _BY_ID[int(mid)]


def module_position_count(mid: int) -> int:
    """Base number of level-2 positions for a module id (see
    CONFIG_KIND_POSITIONS)."""
    return CONFIG_KIND_POSITIONS[module_by_id(mid)["configKind"]]


def module_id_for_file(basename: str) -> int:
    name = basename.rsplit("/", 1)[-1]
    for m in MODULES:
        if m["file"].rsplit("/", 1)[-1] == name or m["legacyFile"].rsplit("/", 1)[-1] == name:
            return m["id"]
    return LEGACY_FILE_TO_ID.get(name, 0)


def migrate_legacy_slot(old_module: int) -> tuple[int, int]:
    return _LEGACY.get(int(old_module), (1, 1))


def registry_for_qml() -> list[dict]:
    return [{"id": m["id"], "name": m["name"], "label": m["label"], "styles": m["styles"], "file": m["file"]} for m in MODULES]
