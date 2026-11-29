"""
CarCatalog — the cars the app knows: one cars/<id>.json profile each (see
backend/cars/profile.py for what a profile holds). The car screen lists
them; a profile marked "hidden" (the desk simulator) is left off that list
but can still be chosen with CAR_PROFILE.
"""
from __future__ import annotations      # `list` is a method name below: annotations stay unevaluated
import glob
import json
import os
from dataclasses import dataclass
from typing import Optional

from backend.tracks.model import name_sort_key
import logging

log = logging.getLogger(__name__)

# Data source types (cars/<car>.json "sources") as the driver reads them.
SOURCE_LABELS = {
    "toyota_poll": "OBD (vLinker)",
    "racebox": "GPS RaceBox",
    "tpms_rtl433": "czujniki ciśnienia opon",
    "pico_can": "moduły CAN (Pico)",
    "mx5_can_sniff": "CAN Mazdy (nasłuch)",
    "analog_addons": "czujniki dodatkowe",
    "sim": "symulacja (biurko)",
}
# What a source type delivers: positions ("gps"), both the car's data and
# positions ("both": the desk simulator), or — every other type, including
# ones added later — the car's own data ("car").
SOURCE_ROLES = {"racebox": "gps", "sim": "both"}


def source_role(source_type: str) -> str:
    """"car", "gps" or "both" (see SOURCE_ROLES)."""
    return SOURCE_ROLES.get(source_type, "car")


@dataclass(frozen=True)
class CarInfo:
    id: str
    name: str
    sources: tuple[str, ...]          # source types, in profile order
    hidden: bool = False

    def source_labels(self) -> list[str]:
        return [SOURCE_LABELS.get(s, s) for s in self.sources]


class CarCatalog:
    def __init__(self, root: str):
        self._dir = os.path.join(root, "cars")

    def _read(self, path: str) -> Optional[CarInfo]:
        car_id = os.path.splitext(os.path.basename(path))[0]
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError("not an object")
        except (OSError, ValueError) as e:
            log.warning(f"[car] cars/{car_id}.json unreadable ({e}) — left out")
            return None
        sources = tuple(str(s.get("type", "")) for s in data.get("sources", []) if isinstance(s, dict))
        return CarInfo(car_id, str(data.get("name") or car_id), sources, bool(data.get("hidden", False)))

    def list(self, include_hidden: bool = False) -> list[CarInfo]:
        cars = [c for c in (self._read(p) for p in glob.glob(os.path.join(self._dir, "*.json")))
                if c is not None and (include_hidden or not c.hidden)]
        return sorted(cars, key=lambda c: name_sort_key(c.name))

    def get(self, car_id: str) -> Optional[CarInfo]:
        if not car_id or os.sep in car_id or car_id.startswith("."):
            return None
        path = os.path.join(self._dir, f"{car_id}.json")
        return self._read(path) if os.path.isfile(path) else None
