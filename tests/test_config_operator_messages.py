"""
The operator's flags and messages (Kafka `event`) come with the uplink: on
whenever KAFKA_ENABLED=1, unless .env turns just them off.
"""
import importlib

import pytest

import config

NAMES = ("KAFKA_EVENTS_ENABLED", "OPERATOR_MESSAGE_MAX_LATE_S")


@pytest.fixture
def reload_config(monkeypatch):
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)
    yield lambda: importlib.reload(config)
    monkeypatch.undo()
    importlib.reload(config)


def test_operator_messages_are_on_by_default_with_a_ten_second_lateness_limit(reload_config):
    cfg = reload_config()
    assert cfg.KAFKA_EVENTS_ENABLED is True
    assert cfg.OPERATOR_MESSAGE_MAX_LATE_S == 10.0


def test_one_line_turns_operator_messages_off(monkeypatch, reload_config):
    monkeypatch.setenv("KAFKA_EVENTS_ENABLED", "0")
    assert reload_config().KAFKA_EVENTS_ENABLED is False


def test_the_lateness_limit_can_be_set(monkeypatch, reload_config):
    monkeypatch.setenv("OPERATOR_MESSAGE_MAX_LATE_S", "3.5")
    assert reload_config().OPERATOR_MESSAGE_MAX_LATE_S == 3.5
