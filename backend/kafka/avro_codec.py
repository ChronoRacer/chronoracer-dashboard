"""
avro_codec — one SensorBatch record as Core reads it off the Chronoracer
Kafka `data` topic.

Schemaless Avro: the datum only, no container-file header and no
schema-registry prefix (Core's decoder is hand-written for exactly
sensor_data.avsc and reads the bytes from offset 0). sensor_data.avsc here
is a verbatim copy of chronoracer/core/avro/sensor_data.avsc; a test pins
that they stay identical.

Contract (chronoracer/docs/component-kafka.md): `timestamp` is the absolute
time of the first reading in nanoseconds, each `delta` the nanoseconds after
it (schema int, so < 2^31), at most 2 s by producer rule — the batcher keeps
that.
"""
import io
import json
from pathlib import Path

from fastavro import parse_schema, schemaless_reader, schemaless_writer

SCHEMA_PATH = Path(__file__).with_name("sensor_data.avsc")
_INT_MAX = 2**31 - 1


def load_schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


_PARSED = parse_schema(load_schema())


def encode(sensor_id: str, timestamp_ns: int, readings: list[tuple[int, float]]) -> bytes:
    """`readings` are (delta_ns, value) pairs, deltas ascending from 0."""
    for delta, _ in readings:
        if not 0 <= delta <= _INT_MAX:
            raise ValueError(f"delta {delta} does not fit the schema's int")
    record = {"sensor_id": sensor_id, "timestamp": int(timestamp_ns),
              "readings": [{"delta": int(d), "value": float(v)} for d, v in readings]}
    buf = io.BytesIO()
    schemaless_writer(buf, _PARSED, record)
    return buf.getvalue()


def decode(data: bytes) -> dict:
    """The record back as a dict (tests, tools); Core never needs this side."""
    return schemaless_reader(io.BytesIO(data), _PARSED)
