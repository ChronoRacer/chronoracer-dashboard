"""Avro encoding of one SensorBatch, schemaless (no header, no schema-registry
prefix): what Core's hand-written decoder reads. The schema file is a copy of
chronoracer/core/avro/sensor_data.avsc and must stay identical to it."""
import io
import pathlib

import pytest
from fastavro import parse_schema, schemaless_reader

from backend.kafka import avro_codec

REPO = pathlib.Path(__file__).resolve().parents[2]
UPSTREAM = REPO.parent / "chronoracer" / "core" / "avro" / "sensor_data.avsc"


def test_encode_round_trips_through_the_schema():
    data = avro_codec.encode("tire_prs_fl", 1_700_000_000_000_000_000, [(0, 2.1), (250_000_000, 2.12)])
    assert isinstance(data, bytes) and len(data) < 64
    assert avro_codec.decode(data) == {
        "sensor_id": "tire_prs_fl", "timestamp": 1_700_000_000_000_000_000,
        "readings": [{"delta": 0, "value": 2.1}, {"delta": 250_000_000, "value": 2.12}]}


def test_the_payload_has_no_header_and_reads_with_the_canonical_schema():
    data = avro_codec.encode("rpm", 1, [(0, 1.0)])
    assert data[:1] != b"\x00"                      # no Confluent wire-format magic byte
    assert data[:4] != b"Obj\x01"                   # no Avro container-file header
    canonical = parse_schema(avro_codec.load_schema())
    assert schemaless_reader(io.BytesIO(data), canonical)["sensor_id"] == "rpm"


def test_delta_must_fit_the_schemas_int():
    with pytest.raises(ValueError):
        avro_codec.encode("rpm", 1, [(2**31, 1.0)])


@pytest.mark.skipif(not UPSTREAM.exists(), reason="chronoracer checkout not next to the dashboard")
def test_schema_copy_matches_chronoracer():
    assert avro_codec.SCHEMA_PATH.read_bytes() == UPSTREAM.read_bytes()
