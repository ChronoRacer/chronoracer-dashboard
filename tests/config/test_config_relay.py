"""
Where the car finds Relay (the service that starts a race on Chronoracer).
"""
import importlib

import pytest

import config


@pytest.fixture
def reload_config(monkeypatch):
    monkeypatch.delenv("RELAY_URL", raising=False)
    yield lambda: importlib.reload(config)
    monkeypatch.undo()
    importlib.reload(config)


def test_relay_is_the_public_one_unless_the_environment_says_otherwise(monkeypatch, reload_config):
    assert reload_config().RELAY_URL.startswith("https://relay.")
    monkeypatch.setenv("RELAY_URL", "http://localhost:8080")
    assert reload_config().RELAY_URL == "http://localhost:8080"
