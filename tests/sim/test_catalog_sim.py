"""The desk simulator as a car: cars/symulator.json is offered on the car
screen, and its one source ("sim") counts as both the car's data and its GPS
on the status screen."""
import os

from backend.app.status import AppStatus
from backend.cars.catalog import SOURCE_LABELS, CarCatalog, source_role
from backend.gps.sample import GpsSample
from backend.screens.cars import source_state

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def test_symulator_profile_is_listed_and_not_hidden():
    catalog = CarCatalog(ROOT)
    car = catalog.get("symulator")
    assert car is not None and not car.hidden
    assert car.name == "Symulator (biurko)" and car.sources == ("sim",)
    assert car in catalog.list()
    assert SOURCE_LABELS["sim"] == "symulacja (biurko)"
    assert source_role("sim") == "both"


def _status(fresh: bool, fix: bool = True) -> dict:
    now = 1000.0
    age = 1.0 if fresh else 60.0
    stamps = {"speed": now - age, "gps_latitude": now - age}
    sample = GpsSample(t=1.0, lat=50.0, lon=20.0, fix=fix, sats=14)
    status = AppStatus("Symulator (biurko)", lambda: sample, lambda: stamps,
                       {"speed": "sim", "gps_latitude": "sim"}, lambda: [], clock=lambda: now)
    return status.status()


def test_both_role_counts_as_obd_and_gps():
    fresh = _status(fresh=True)
    assert fresh["obd"] is True and fresh["gpsFix"] is True and fresh["gpsSats"] == 14
    stale = _status(fresh=False)
    assert stale["obd"] is False and stale["gpsFix"] is False


def test_source_state_for_both():
    assert source_state("sim", _status(True)) == "dane są, fix 14 sat."
    assert source_state("sim", _status(True, fix=False)) == "dane są, bez fixa"
    assert source_state("sim", _status(False)) == "brak danych"
