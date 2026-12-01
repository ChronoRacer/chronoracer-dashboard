"""
Local recording of values (in drives.db, obd_full_log.csv, sesja_*.csv) is off unless the
environment — on the car, .env sourced by start-dashboard.sh — turns it on.
"""
import importlib

import pytest

import config

SWITCHES = ("DRIVE_STORE_ENABLED", "CSV_LOG_ENABLED", "RAW_SAMPLE_LOG")


@pytest.fixture
def reload_config(monkeypatch):
    for name in SWITCHES:
        monkeypatch.delenv(name, raising=False)
    yield lambda: importlib.reload(config)
    monkeypatch.undo()
    importlib.reload(config)


def test_all_local_recording_is_off_by_default(reload_config):
    cfg = reload_config()
    assert [getattr(cfg, name) for name in SWITCHES] == [False, False, False]


@pytest.mark.parametrize("name", SWITCHES)
def test_one_line_turns_a_recorder_on(monkeypatch, reload_config, name):
    monkeypatch.setenv(name, "1")
    assert getattr(reload_config(), name) is True


def test_launcher_no_longer_forces_the_sample_log():
    launcher = (config.__file__.rsplit("/", 1)[0] + "/start-dashboard.sh")
    assert "RAW_SAMPLE_LOG=\"${RAW_SAMPLE_LOG:-1}\"" not in open(launcher, encoding="utf-8").read()
