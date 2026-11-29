"""
The cars package's contracts, apart from their implementations, so screens
and start-up code never depend on how cars are stored.

  CarDirectory       the cars the app knows (CarCatalog: cars/*.json)
  CarSelectionStore  the driver's remembered choice (JsonCarSelection)
"""
from __future__ import annotations      # `list` is a method name below: annotations stay unevaluated
from typing import Optional, Protocol

from backend.cars.catalog import CarInfo


class CarDirectory(Protocol):
    def list(self, include_hidden: bool = False) -> list[CarInfo]:
        """The cars to choose from, by name (hidden ones — the desk simulator —
        only when asked)."""

    def get(self, car_id: str) -> Optional[CarInfo]: ...


class CarSelectionStore(Protocol):
    def load(self) -> Optional[str]: ...
    def save(self, car_id: str) -> None: ...
