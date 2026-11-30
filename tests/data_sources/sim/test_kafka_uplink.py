"""The desk simulator through the real Chronoracer producer: every channel
the simulator publishes ends up as an Avro SensorBatch on `data`, keyed by
the channel's kafka_id, with readings stamped at the bus time. No broker —
the producer is the fake of tests/kafka/test_service.py."""
from backend.channels.definitions import BY_KEY
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.sim.channels import SENSOR_KEYS
from backend.data_sources.sim.service import SimService
from backend.kafka import avro_codec
from backend.kafka.kafka_service import KafkaTelemetryService
from tests.kafka.test_service import Producer
from tests.data_sources.sim.test_service import Clock, run


def test_every_simulated_channel_reaches_kafka_as_a_sensor_batch():
    bus, clock = TelemetryBus(), Clock()
    producer = Producer()
    kafka = KafkaTelemetryService(bus, bootstrap="laptop:9092", producer=producer,
                                  clock_ns=lambda: int(clock.t * 1e9))
    sim = SimService(bus, {"SIM_SENSOR_HZ": 6, "SIM_GPS_HZ": 25}, clock=clock, sleep=lambda s: None)
    run(clock, sim, 1.0)
    kafka.flush()

    keys = {k for _, k, _ in producer.sent}
    assert keys == {BY_KEY[k]["kafka_id"] for k in SENSOR_KEYS}
    assert all(t == "data" for t, _, _ in producer.sent)
    batches = {k: avro_codec.decode(v) for _, k, v in producer.sent}
    assert all(b["sensor_id"] == k for k, b in batches.items())
    assert 5 <= len(batches["speed"]["readings"]) <= 7                  # 6 Hz for one second
    assert 24 <= len(batches[BY_KEY["gps_lat"]["kafka_id"]]["readings"]) <= 26
    for b in batches.values():
        deltas = [r["delta"] for r in b["readings"]]
        assert deltas == sorted(deltas) and 0 <= deltas[-1] <= 2_000_000_000
    assert kafka.stats()["skipped"] == 0 and kafka.stats()["readings"] == sum(len(b["readings"]) for b in batches.values())
