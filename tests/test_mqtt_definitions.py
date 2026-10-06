"""MQTT 'definitions' and telemetry fields come from the channel registry:
only this car's channels, its limits, one field name per quantity. No broker:
the service is built without __init__ with a fake client."""
import json
import pathlib
import threading

from backend.cars.profile import load_profile
from backend.channels.registry import ChannelRegistry
from backend.data_sources.toyota_poll_service import poll_channels
from backend.mqtt.mqtt_service import MqttTelemetryService, split_schema

REPO = pathlib.Path(__file__).resolve().parents[1]


class Client:
    def __init__(self):
        self.sent = []

    def publish(self, topic, payload, qos=0):
        self.sent.append((topic, payload))


class Controls:
    def describe(self):
        return []


def _svc(tmp_path):
    s = MqttTelemetryService.__new__(MqttTelemetryService)
    s._client, s._topic_comm, s._qos, s._car_key = Client(), "car/comm", 1, "car-95"
    s._controls, s._lock, s._last_defs_ts = Controls(), threading.Lock(), 0.0
    car = load_profile("corolla_hev", root=str(REPO), limits_path=str(tmp_path / "l.json"))
    s.set_registry(ChannelRegistry(car, poll_channels() | {"gps_speed"}))
    return s


def test_definitions_list_only_the_cars_channels_with_its_limits(tmp_path):
    s = _svc(tmp_path)
    s._publish_definitions()
    msg = json.loads(s._client.sent[-1][1])
    by = {x["key"]: x for x in msg["sensors"]}
    assert set(by) == poll_channels() | {"gps_speed"}
    assert by["rpm"]["max"] == 6500 and "warning" not in by["rpm"]
    assert (by["coolant_temp"]["warning"], by["coolant_temp"]["alarm"]) == (105, 113)
    assert by["coolant_temp"]["dashLabel"] == "Coolant"
    assert msg["sources"]["obd"]


def test_telemetry_fields_use_one_name_per_quantity():
    fields, extra = split_schema({"coolant_temp": 60.0, "oil_temp": 90.0, "rpm": 1800.0,
                                  "gps_speed": 50.0})
    assert fields == {"coolantTempC": 60.0, "oilTempC": 90.0, "speedKmh": 50.0}
    assert extra == {"rpm": 1800.0}
