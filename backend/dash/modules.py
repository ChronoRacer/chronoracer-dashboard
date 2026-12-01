"""Registry of the slot modules: one table instead of four duplicated lists.
`file` is the module's QML file relative to frontend/dash/ (loaded by DashView.qml)."""

MODULES = [
    {"id": 1, "name": "nadzor", "label": "Pojedynczy",    "file": "modules/SingleGauge.qml", "configKind": "single"},
    {"id": 2, "name": "jeden",  "label": "Pojedynczy",    "file": "modules/SingleGaugeV2.qml", "configKind": "single"},
    {"id": 3, "name": "dwa",    "label": "Dwa kanały",    "file": "modules/TwoSlot.qml", "configKind": "pair"},
    {"id": 4, "name": "cztery", "label": "Cztery kanały", "file": "modules/FourGauges.qml", "configKind": "multi4"},
    {"id": 5, "name": "szesc",  "label": "Sześć kanałów", "file": "modules/SixData.qml", "configKind": "multi6"},
    {"id": 6, "name": "opony",  "label": "Opony",         "file": "modules/TirePressure.qml", "configKind": "none"},
    # Map with the car's live GPS position.
    {"id": 8, "name": "mapa",   "label": "Mapa",          "file": "modules/MapSlot.qml", "configKind": "none"},
]
CYCLE_ORDER = [m["id"] for m in MODULES]

# Old index 5 was the race-info panel, retired 2026-10-28: it falls back to module 1.
_LEGACY = {0: 1, 4: 1, 7: 2, 8: 3, 6: 4, 3: 5, 2: 5, 1: 6, 5: 1}
# Every historical filename that has ever named a module slot, keyed to the
# new id — module_id_for_file() also matches m["file"] directly, so most
# of these are redundant today, but this table is the one place that stays
# correct if a name is reused across two historical schemes.
LEGACY_FILE_TO_ID = {
    "SingleGauge.qml": 1, "single_gauge.qml": 1, "QML/LiveChart.qml": 1, "LiveChart.qml": 1,
    "SingleGaugeV2.qml": 2, "single_gauge_v2.qml": 2,
    "TwoSlot.qml": 3, "two_slot.qml": 3,
    "FourGauges.qml": 4, "four_gauges.qml": 4,
    "SixData.qml": 5, "six_data.qml": 5, "temp_bars.qml": 5,
    "TirePressure.qml": 6, "tire_pressure.qml": 6,
    "MapSlot.qml": 8, "map_slot.qml": 8,
}

_BY_ID = {m["id"]: m for m in MODULES}


def module_by_id(mid: int) -> dict:
    return _BY_ID[int(mid)]


def module_has_menu(mid: int) -> bool:
    """Whether the module has channels for the driver to choose. Opony and Mapa
    show fixed things: a menu over them would only hide the live reading
    (ruling 2026-09-12), so OK on their slot opens nothing."""
    return module_by_id(mid)["configKind"] != "none"


def module_id_for_file(basename: str) -> int:
    name = basename.rsplit("/", 1)[-1]
    for m in MODULES:
        if m["file"].rsplit("/", 1)[-1] == name:
            return m["id"]
    return LEGACY_FILE_TO_ID.get(name, 0)


def migrate_legacy_slot(old_module: int) -> int:
    return _LEGACY.get(int(old_module), 1)


def registry_for_qml() -> list[dict]:
    return [{"id": m["id"], "name": m["name"], "label": m["label"], "file": m["file"]} for m in MODULES]
