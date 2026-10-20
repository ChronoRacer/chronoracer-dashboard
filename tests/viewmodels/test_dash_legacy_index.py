"""
DashView.qml still picks a slot's file from its own index list
(sectionSensorSelection → `modules[i]`). Every module in the registry must be
in that list at the index _ID_TO_LEGACY_INDEX (backend/viewmodels/dash.py) gives it — the map
(module 8) was missing, so a layout switch or the editor's module cycle put
the default gauge where the map should be.
"""
import pathlib
import re

from backend.dash.modules import MODULES
from backend.viewmodels.dash import _ID_TO_LEGACY_INDEX

DASH = pathlib.Path(__file__).resolve().parents[2] / "frontend" / "dash" / "DashView.qml"


def _legacy_files():
    block = re.search(r"readonly property var modules: \[(.*?)\]", DASH.read_text(), re.S).group(1)
    return re.findall(r'"([^"]*)"', block)


def test_every_module_has_its_file_at_its_legacy_index():
    files = _legacy_files()
    for m in MODULES:
        idx = _ID_TO_LEGACY_INDEX.get(m["id"])
        assert idx is not None, f"module {m['id']} ({m['name']}) has no legacy index"
        assert files[idx] == m["file"], (m["id"], idx, files[idx])
