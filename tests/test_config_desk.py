"""
The desk switches (a laptop instead of the car's Pi and panel) are off unless
asked for: the car reads its USB keyboards and fills its panel.
"""
import importlib

import pytest

import config

NAMES = ("INPUTS", "DASH_WINDOWED")


@pytest.fixture
def reload_config(monkeypatch):
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)
    yield lambda: importlib.reload(config)
    monkeypatch.undo()
    importlib.reload(config)


def test_the_car_reads_its_keyboards_and_fills_its_panel(reload_config):
    cfg = reload_config()
    assert cfg.INPUTS == ["keyboard"]
    assert cfg.DASH_WINDOWED is False


def test_a_desk_asks_for_the_window_and_its_keys(monkeypatch, reload_config):
    monkeypatch.setenv("INPUTS", "window")
    monkeypatch.setenv("DASH_WINDOWED", "1")
    cfg = reload_config()
    assert cfg.INPUTS == ["window"]
    assert cfg.DASH_WINDOWED is True
