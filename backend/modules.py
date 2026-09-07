"""Rejestr modułów slotów: jedna tablica zamiast czterech zduplikowanych list."""

MODULES = [
    {"id": 1, "name": "nadzor", "file": "single_gauge.qml",    "legacyFile": "single_gauge.qml",    "styles": 2, "configKind": "single"},
    {"id": 2, "name": "jeden",  "file": "single_gauge_v2.qml", "legacyFile": "single_gauge_v2.qml", "styles": 3, "configKind": "single"},
    {"id": 3, "name": "dwa",    "file": "two_slot.qml",        "legacyFile": "two_slot.qml",        "styles": 2, "configKind": "pair"},
    {"id": 4, "name": "cztery", "file": "four_gauges.qml",     "legacyFile": "four_gauges.qml",     "styles": 1, "configKind": "multi4"},
    {"id": 5, "name": "szesc",  "file": "six_data.qml",        "legacyFile": "six_data.qml",        "styles": 2, "configKind": "multi6"},
    {"id": 6, "name": "opony",  "file": "tire_pressure.qml",   "legacyFile": "tire_pressure.qml",   "styles": 1, "configKind": "none"},
    {"id": 7, "name": "wyscig", "file": "race_info.qml",       "legacyFile": "race_info.qml",       "styles": 1, "configKind": "none"},
]
CYCLE_ORDER = [m["id"] for m in MODULES]

_LEGACY = {0: (1, 1), 4: (1, 2), 7: (2, 1), 8: (3, 1), 6: (4, 1), 3: (5, 1), 2: (5, 2), 1: (6, 1), 5: (7, 1)}
LEGACY_FILE_TO_ID = {"temp_bars.qml": 5, "LiveChart.qml": 1}
_BY_ID = {m["id"]: m for m in MODULES}


def module_by_id(mid: int) -> dict:
    return _BY_ID[int(mid)]


def module_id_for_file(basename: str) -> int:
    name = basename.rsplit("/", 1)[-1]
    for m in MODULES:
        if m["file"].rsplit("/", 1)[-1] == name or m["legacyFile"].rsplit("/", 1)[-1] == name:
            return m["id"]
    return LEGACY_FILE_TO_ID.get(name, 0)


def migrate_legacy_slot(old_module: int) -> tuple[int, int]:
    return _LEGACY.get(int(old_module), (1, 1))


def registry_for_qml() -> list[dict]:
    return [{"id": m["id"], "name": m["name"], "styles": m["styles"], "file": m["file"]} for m in MODULES]
