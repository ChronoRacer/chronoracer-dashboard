"""docs/corolla_channels.json lists exactly the Corolla's channels and is up to date."""
import json
import pathlib

from backend.data_sources.toyota_poll_service import poll_channels
from tools.export_channels import OUT, build


def test_every_corolla_channel_is_described_once():
    keys = [c["key"] for c in build()["channels"]]
    assert sorted(keys) == sorted(poll_channels())


def test_committed_json_matches_the_code():
    assert json.loads(pathlib.Path(OUT).read_text(encoding="utf-8")) == build(), \
        "run ./venv/bin/python tools/export_channels.py"
