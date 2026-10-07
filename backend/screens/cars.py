"""
Samochód — which car the app runs as.

This is the only place the car changes, and it is reachable from the main
menu only (never in a drive or a race). A new choice is saved and applied
by restarting the app: the old car's data sources stop and the new car's
start from scratch. A choice that cannot be saved never restarts — the app
would come back as the same car.
"""
from typing import Callable, Optional

from backend.app.ports import StatusProvider
from backend.app.restart import AppRestarter
from backend.cars.catalog import CarCatalog, CarInfo
from backend.cars.selection import CarSelectionStore
from backend.shell import fmt
from backend.shell.widgets import Column, ConfirmDialog, InfoDialog, ListScreen, Row

# Source types whose data is "the car's own" — StatusProvider's "obd" flag
# (any car channel fresh within 5 s) says whether they deliver.
CAR_DATA_SOURCES = frozenset({"toyota_poll", "pico_can", "mx5_can_sniff", "analog_addons", "tpms_rtl433"})


def source_state(source_type: str, status: dict) -> str:
    """How a source of the car in use is doing, for the side panel."""
    if source_type in CAR_DATA_SOURCES:
        return "dane są" if status.get("obd") else "brak danych"
    if source_type == "racebox":
        return f"fix, {int(status.get('gpsSats') or 0)} sat." if status.get("gpsFix") else "bez fixa"
    return fmt.NONE                      # the simulator, or a source the status doesn't cover


class CarListScreen(ListScreen):
    def __init__(self, catalog: CarCatalog, active_id: str, status: StatusProvider,
                 selection: CarSelectionStore, restarter: AppRestarter,
                 channel_count: Optional[Callable[[], int]] = None):
        super().__init__("Samochód")
        self._catalog = catalog
        self._active = active_id
        self._status = status
        self._selection = selection
        self._restarter = restarter
        self._channel_count = channel_count
        self._cars: dict[str, CarInfo] = {}
        self._channels: Optional[int] = None

    def columns(self) -> list[Column]:
        return [Column("name", "Auto", 0.7), Column("state", "", 0.3)]

    def load_rows(self) -> list[Row]:
        cars = self._catalog.list()          # hidden profiles (the desk simulator) are not offered
        self._cars = {c.id: c for c in cars}
        # Counted once here, not per redraw: the count reads the car's limits file.
        self._channels = self._channel_count() if self._channel_count is not None else None
        return [Row({"name": c.name, "state": "wybrane" if c.id == self._active else ""}, c.id,
                    "active" if c.id == self._active else "") for c in cars]

    def on_enter(self) -> None:
        self.refresh()
        self.select_key(self._active)

    def empty_text(self) -> str:
        return "Brak profili aut (katalog cars/)"

    def detail(self, row: Row) -> Optional[dict]:
        car = self._cars.get(row.key)
        if car is None:
            return None
        if car.id != self._active:           # nothing runs for it, so only what it would use
            return {"title": car.name, "lines": [{"label": label, "value": ""} for label in car.source_labels()]}
        status = self._status.status()
        lines = [{"label": label, "value": source_state(kind, status)}
                 for kind, label in zip(car.sources, car.source_labels())]
        if self._channels is not None:
            lines.append({"label": "Kanały", "value": str(self._channels)})
        return {"title": car.name, "lines": lines}

    def on_ok(self, row: Row) -> None:
        car = self._cars.get(row.key)
        if car is None:
            return
        if car.id == self._active:
            self.nav.toast("To auto jest już wybrane")
            return
        self.nav.push(ConfirmDialog("Zmienić auto?", f"Aplikacja uruchomi się ponownie jako: {car.name}.",
                                    lambda: self._switch(car)))

    def _switch(self, car: CarInfo) -> None:
        try:
            self._selection.save(car.id)
        except OSError as e:
            self.nav.push(InfoDialog("Nie zmieniono auta",
                                     f"Nie udało się zapisać wyboru auta: {e.strerror or e}", "error"))
            return
        self._restarter.restart()
