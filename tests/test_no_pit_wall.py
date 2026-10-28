"""The pit-wall side of the dash is gone (rulings 2026-10-28): the one-sentence
verdict and its chart history, the display_state mirror with the remote
button, the ControlCenter, and the RaceInfo module with its race/stint
timers. Chronoracer has no server→car channel; what stays is local, plus the
flags/takeover/inbox the driver may still get one day. Nothing may bring
the rest back quietly."""
import importlib
import inspect
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _gone(module: str):
    rel = module.replace(".", "/") + ".py"
    assert not (ROOT / rel).exists(), rel
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(module)


# ── verdict ──────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("name", ["backend.dash.verdict", "backend.dash.chart_service"])
def test_verdict_modules_do_not_exist(name):
    _gone(name)


def test_alerts_and_dash_take_no_chart_service():
    from backend.viewmodels.alerts import AlertsViewModel
    from backend.viewmodels.dash import DashViewModel
    assert "chart_service" not in inspect.signature(AlertsViewModel.__init__).parameters
    assert "chart_service" not in inspect.signature(DashViewModel.__init__).parameters
    assert not hasattr(AlertsViewModel, "verdictText")
    assert not hasattr(DashViewModel, "channelStats")


# ── display_state mirror / remote button ─────────────────────────────────────
def test_display_state_module_does_not_exist():
    _gone("backend.dash.display_state")


def test_dash_has_no_mirror_or_remote_button():
    from backend.viewmodels.dash import DashViewModel
    for name in ("report_ui", "report_menu", "layout_changed", "handle_remote_button",
                 "set_remote_router", "gaugeMenuHint", "_schedule_display_publish"):
        assert not hasattr(DashViewModel, name), name
    assert "alerts_snapshot" not in inspect.signature(DashViewModel.__init__).parameters


def test_alerts_do_not_ask_for_a_republish():
    from backend.viewmodels.alerts import AlertsViewModel
    assert "request_display_publish" not in inspect.signature(AlertsViewModel.__init__).parameters
    assert not hasattr(AlertsViewModel, "snapshot")


def test_menu_bridge_has_no_mirror():
    from backend.menu.bridge import MenuBridge
    assert "mirror" not in inspect.signature(MenuBridge.__init__).parameters


def test_module_menu_builds_no_mirror_payload():
    import backend.dash.module_menu as mm
    assert not hasattr(mm, "menu_payload")


def test_qml_modules_report_nothing():
    for qml in (ROOT / "frontend" / "dash").rglob("*.qml"):
        text = qml.read_text()
        assert "report_ui" not in text and "layout_changed" not in text, qml.name


# ── ControlCenter ────────────────────────────────────────────────────────────
def test_controls_package_does_not_exist():
    assert not (ROOT / "backend" / "controls").exists()
    assert not (ROOT / "config" / "controls_policy.json").exists()
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("backend.controls.controls")


def test_dash_listens_to_no_remote_setting():
    from backend.viewmodels.dash import DashViewModel
    for name in ("set_controls", "applyLimit", "_on_set_limit", "_on_set_layout", "_on_night",
                 "_on_set_profile", "_on_save_layout", "_guard_layout"):
        assert not hasattr(DashViewModel, name), name


def test_limits_port_needs_only_the_registry():
    from backend.app.dashboard_ports import RegistryLimitsPort
    assert list(inspect.signature(RegistryLimitsPort.__init__).parameters) == ["self", "registry"]


# ── RaceInfo / race & stint timers ───────────────────────────────────────────
@pytest.mark.parametrize("name", ["backend.viewmodels.race_info", "backend.stint.timers", "backend.timing.parse"])
def test_race_info_modules_do_not_exist(name):
    _gone(name)


def test_race_info_module_is_not_in_the_registry():
    from backend.dash.modules import MODULES, CYCLE_ORDER, module_id_for_file
    assert all(m["name"] != "wyscig" and m["id"] != 7 for m in MODULES)
    assert 7 not in CYCLE_ORDER
    assert module_id_for_file("RaceInfo.qml") == 0
    assert not (ROOT / "frontend" / "dash" / "modules" / "RaceInfo.qml").exists()


def test_no_race_info_context_property():
    from backend.app.bootstrap import context_properties
    assert "race_info" not in inspect.signature(context_properties).parameters


def test_state_dir_lists_no_timer_files():
    from backend.app.state_dir import STATE_FILES
    assert "race_config.json" not in STATE_FILES and "timer_state.json" not in STATE_FILES
