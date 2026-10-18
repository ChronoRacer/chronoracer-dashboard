"""
The Auth0 client secret for the Chronoracer Kafka (KAFKA_OAUTH_CLIENT_SECRET)
comes from OKTA_CLIENT_SECRET in the environment or falls back to a gitignored
secrets_local.py. On the car it may sit in backend/ (it used to be found
because backend/ was on sys.path) or in the repo root next to config.py —
both must keep working, or the producer silently cannot authenticate.
"""
import importlib
import sys
import types

import pytest

import config


@pytest.fixture
def reload_config(monkeypatch):
    monkeypatch.delenv("OKTA_CLIENT_SECRET", raising=False)
    yield lambda: importlib.reload(config)
    monkeypatch.undo()
    importlib.reload(config)


def _fake(name, value):
    mod = types.ModuleType(name)
    mod.OKTA_CLIENT_SECRET = value
    return mod


def test_secrets_in_backend_dir(monkeypatch, reload_config):
    monkeypatch.setitem(sys.modules, "backend.secrets_local", _fake("backend.secrets_local", "from-backend"))
    assert reload_config().KAFKA_OAUTH_CLIENT_SECRET == "from-backend"


def test_secrets_in_repo_root(monkeypatch, reload_config):
    monkeypatch.setitem(sys.modules, "backend.secrets_local", None)   # None in sys.modules → ImportError
    monkeypatch.setitem(sys.modules, "secrets_local", _fake("secrets_local", "from-root"))
    assert reload_config().KAFKA_OAUTH_CLIENT_SECRET == "from-root"


def test_env_wins(monkeypatch, reload_config):
    monkeypatch.setitem(sys.modules, "backend.secrets_local", _fake("backend.secrets_local", "from-backend"))
    monkeypatch.setenv("OKTA_CLIENT_SECRET", "from-env")
    assert reload_config().KAFKA_OAUTH_CLIENT_SECRET == "from-env"


def test_no_secret_anywhere_is_empty_not_an_error(monkeypatch, reload_config):
    monkeypatch.setitem(sys.modules, "backend.secrets_local", None)
    monkeypatch.setitem(sys.modules, "secrets_local", None)
    assert reload_config().KAFKA_OAUTH_CLIENT_SECRET == ""
