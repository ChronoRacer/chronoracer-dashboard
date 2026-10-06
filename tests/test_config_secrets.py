"""
MQTT_PASS falls back to a gitignored secrets_local.py. On the car it may sit
in backend/ (it used to be found because backend/ was on sys.path) or in the
repo root next to config.py — both must keep working, or the dash silently
connects without a password.
"""
import importlib
import sys
import types

import pytest

import config


@pytest.fixture
def reload_config(monkeypatch):
    monkeypatch.delenv("MQTT_PASS", raising=False)
    yield lambda: importlib.reload(config)
    monkeypatch.undo()
    importlib.reload(config)


def _fake(name, value):
    mod = types.ModuleType(name)
    mod.MQTT_PASS = value
    return mod


def test_secrets_in_backend_dir(monkeypatch, reload_config):
    monkeypatch.setitem(sys.modules, "backend.secrets_local", _fake("backend.secrets_local", "from-backend"))
    assert reload_config().MQTT_PASS == "from-backend"


def test_secrets_in_repo_root(monkeypatch, reload_config):
    monkeypatch.setitem(sys.modules, "backend.secrets_local", None)   # None in sys.modules → ImportError
    monkeypatch.setitem(sys.modules, "secrets_local", _fake("secrets_local", "from-root"))
    assert reload_config().MQTT_PASS == "from-root"


def test_env_wins(monkeypatch, reload_config):
    monkeypatch.setitem(sys.modules, "backend.secrets_local", _fake("backend.secrets_local", "from-backend"))
    monkeypatch.setenv("MQTT_PASS", "from-env")
    assert reload_config().MQTT_PASS == "from-env"
