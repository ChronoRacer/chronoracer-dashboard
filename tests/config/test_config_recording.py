"""
Recording of values into drives.db is off unless the environment — on the
car, .env sourced by start-dashboard.sh — turns it on. The two CSV logs are
gone (2026-12-01).
"""
import importlib

import pytest

import config


@pytest.fixture
def reload_config(monkeypatch):
    monkeypatch.delenv("DRIVE_STORE_ENABLED", raising=False)
    yield lambda: importlib.reload(config)
    monkeypatch.undo()
    importlib.reload(config)


def test_recording_of_values_is_off_by_default(reload_config):
    assert reload_config().DRIVE_STORE_ENABLED is False


def test_one_line_turns_it_on(monkeypatch, reload_config):
    monkeypatch.setenv("DRIVE_STORE_ENABLED", "1")
    assert reload_config().DRIVE_STORE_ENABLED is True


def test_the_csv_logs_are_gone():
    assert not any(hasattr(config, name) for name in ("CSV_LOG_ENABLED", "CSV_LOG_PERIOD", "RAW_SAMPLE_LOG"))
