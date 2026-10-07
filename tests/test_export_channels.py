"""docs/corolla_channels.json lists exactly the Corolla's channels and is up to date."""
import json
import pathlib

from backend.data_sources.toyota_poll_service import poll_channels
from tools.export_channels import OUT, build


def test_every_corolla_channel_is_described_once():
    from tools.export_channels import NAMES
    sensors = build()["sensors"]
    from backend.data_sources.racebox_service import RaceBoxService
    car_and_gps = poll_channels() | RaceBoxService.channels(None)
    assert sorted(NAMES[k] for k in car_and_gps) == sorted(s["name"] for s in sensors)


def test_names_are_short_unique_ascii():
    names = [s["name"] for s in build()["sensors"]]
    assert len(names) == len(set(names))
    assert all(len(n) <= 12 and n.isascii() and n.replace("_", "").isalnum() for n in names)


def test_only_measurement_fields():
    assert all(set(s) == {"name", "unit", "min", "max", "description"} for s in build()["sensors"])


def test_committed_json_matches_the_code():
    assert json.loads(pathlib.Path(OUT).read_text(encoding="utf-8")) == build(), \
        "run ./venv/bin/python tools/export_channels.py"
