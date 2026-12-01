"""
The launch options saved by Ustawienia › Opcje aplikacji
(STATE_DIR/APP_OPTIONS_PATH) are what config.py uses when the environment
does not set them; the environment still wins, and a file that can't be
read, or a value that isn't one, leaves the default.
"""
import importlib
import json

import pytest

import config

NAMES = ("DRIVE_STORE_ENABLED", "KAFKA_ENABLED", "KAFKA_EVENTS_ENABLED", "RACEBOX_ENABLED",
         "KAFKA_FLUSH_INTERVAL", "OPERATOR_MESSAGE_MAX_LATE_S")


@pytest.fixture
def saved(monkeypatch, tmp_path):
    """Write the options file, point config at it, reload config."""
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)
    path = tmp_path / "app_options.json"
    monkeypatch.setenv("APP_OPTIONS_PATH", str(path))

    def load(text):
        path.write_text(text, encoding="utf-8")
        return importlib.reload(config)
    yield load
    monkeypatch.undo()
    importlib.reload(config)


def test_saved_options_are_used(saved):
    cfg = saved(json.dumps({"DRIVE_STORE_ENABLED": "1", "KAFKA_ENABLED": "1", "KAFKA_EVENTS_ENABLED": "0",
                            "RACEBOX_ENABLED": "0", "KAFKA_FLUSH_INTERVAL": "2", "OPERATOR_MESSAGE_MAX_LATE_S": "30"}))
    assert (cfg.DRIVE_STORE_ENABLED, cfg.KAFKA_ENABLED, cfg.KAFKA_EVENTS_ENABLED, cfg.RACEBOX_ENABLED,
            cfg.KAFKA_FLUSH_INTERVAL, cfg.OPERATOR_MESSAGE_MAX_LATE_S) == (True, True, False, False, 2.0, 30.0)


def test_the_environment_wins(saved, monkeypatch):
    monkeypatch.setenv("KAFKA_ENABLED", "0")
    assert saved(json.dumps({"KAFKA_ENABLED": "1"})).KAFKA_ENABLED is False


@pytest.mark.parametrize("text", ["{to nie json", "[1, 2]", json.dumps({"KAFKA_FLUSH_INTERVAL": "szybko"}),
                                  json.dumps({"KAFKA_FLUSH_INTERVAL": 2})])
def test_what_cannot_be_read_leaves_the_defaults(saved, text):
    cfg = saved(text)
    assert (cfg.KAFKA_FLUSH_INTERVAL, cfg.KAFKA_ENABLED) == (0.5, False)


def test_only_the_options_are_read_from_the_file(saved):
    assert saved(json.dumps({"OBD_PORT": "/dev/ttyX", "CAR_PROFILE": "mx5_nc"})).OBD_PORT == ""
