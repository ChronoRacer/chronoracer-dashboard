"""The one-sentence verdict and its chart history are gone (ruling 2026-10-28:
alarms will be shown another way). Nothing may bring them back quietly."""
import importlib
import inspect
import pathlib

import pytest

BACKEND = pathlib.Path(__file__).resolve().parents[1] / "backend"


@pytest.mark.parametrize("name", ["backend.dash.verdict", "backend.dash.chart_service"])
def test_verdict_modules_do_not_exist(name):
    assert not (BACKEND / "dash" / (name.rsplit(".", 1)[1] + ".py")).exists()
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(name)


def test_alerts_and_dash_take_no_chart_service():
    from backend.viewmodels.alerts import AlertsViewModel
    from backend.viewmodels.dash import DashViewModel
    assert "chart_service" not in inspect.signature(AlertsViewModel.__init__).parameters
    assert "chart_service" not in inspect.signature(DashViewModel.__init__).parameters
    assert not hasattr(AlertsViewModel, "verdictText")
    assert not hasattr(DashViewModel, "channelStats")


def test_display_state_has_no_verdict():
    from backend.dash.display_state import build_display_state
    assert "verdict" not in inspect.signature(build_display_state).parameters
