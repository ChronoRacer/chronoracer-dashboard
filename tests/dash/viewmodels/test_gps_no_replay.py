"""Session replay was never wired to a screen and read a database schema
that no longer exists; it is gone. A replay source, if ever wanted, is a
data source next to the simulator (backend/data_sources/)."""
import importlib
import pathlib

import pytest

REPO = pathlib.Path(__file__).resolve().parents[3]


def test_replay_service_is_gone():
    assert not (REPO / "backend" / "data_sources" / "replay_service.py").exists()
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("backend.data_sources.replay_service")


def test_gps_view_model_has_no_replay_api(qapp):
    from backend.data_bus.telemetry_bus import TelemetryBus
    from backend.dash.viewmodels.gps import GpsViewModel
    g = GpsViewModel(TelemetryBus())
    for name in ("startReplay", "stopReplay", "getSessionFiles", "replayActive", "replayProgress", "replayChanged"):
        assert not hasattr(g, name), name
