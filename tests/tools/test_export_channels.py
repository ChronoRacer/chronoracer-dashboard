"""docs/corolla_channels.json lists exactly the Corolla's channels and is up to date."""
import json
import pathlib

from backend.data_sources.toyota_poll_service import poll_channels
from tools.export_channels import OUT, build


def test_every_corolla_channel_is_described_once():
    from backend.channels.definitions import BY_KEY
    sensors = build()["sensors"]
    from backend.data_sources.racebox_service import RaceBoxService
    car_and_gps = poll_channels() | RaceBoxService.channels(None)
    assert sorted(BY_KEY[k]["kafka_id"] for k in car_and_gps) == sorted(s["name"] for s in sensors)


def test_wire_names_are_what_the_producer_sends():
    # One source of truth: the name promised to the server is the kafka_id.
    from backend.channels.definitions import BY_KAFKA_ID
    assert all(s["name"] in BY_KAFKA_ID for s in build()["sensors"])


def test_names_are_short_unique_ascii():
    names = [s["name"] for s in build()["sensors"]]
    assert len(names) == len(set(names))
    assert all(len(n) <= 12 and n.isascii() and n.replace("_", "").isalnum() for n in names)


def test_only_measurement_fields():
    assert all(set(s) == {"name", "unit", "min", "max", "description"} for s in build()["sensors"])


def test_committed_json_matches_the_code():
    assert json.loads(pathlib.Path(OUT).read_text(encoding="utf-8")) == build(), \
        "run ./venv/bin/python tools/export_channels.py"
