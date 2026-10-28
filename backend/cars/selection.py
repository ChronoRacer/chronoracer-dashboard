"""
Which car the app runs as. The driver picks it on the car screen (main menu
only — never during a drive or a race); the choice is kept in a small JSON
file (device state, not in git) and applied by restarting the app.

resolve_car() decides at start-up: CAR_PROFILE in the environment (an
operator override) beats the remembered choice, which beats the default; a
name with no cars/<name>.json is reported and skipped instead of stopping
the app in the car.
"""
import json
import os
from typing import Optional

from backend.cars.contracts import CarDirectory
import logging

log = logging.getLogger(__name__)


class JsonCarSelection:
    """CarSelectionStore (backend/cars/contracts.py) in a small JSON file."""

    def __init__(self, path: str):
        self._path = path

    def load(self) -> Optional[str]:
        try:
            with open(self._path, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            return None
        except (OSError, ValueError) as e:
            log.warning(f"[car] {self._path} unreadable ({e}) — ignored")
            return None
        car = data.get("car") if isinstance(data, dict) else None
        return car if isinstance(car, str) and car else None

    def save(self, car_id: str) -> None:
        tmp = self._path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"car": car_id}, f)
        os.replace(tmp, self._path)


def resolve_car(env: Optional[str], stored: Optional[str], default: str, catalog: CarDirectory) -> str:
    for origin, car in (("CAR_PROFILE", env), ("the remembered choice", stored)):
        if not car:
            continue
        if catalog.get(car) is not None:
            return car
        log.warning(f"[car] {origin} names {car!r}, but there is no cars/{car}.json — ignored")
    return default
