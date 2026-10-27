"""
Guards the backend layout: every backend module is imported one way
(backend.<...>), nothing puts backend/ itself on sys.path, and the tools/
scripts still start. Two import paths for one file mean two module objects
with two copies of their state — this keeps that from coming back.
"""
import ast
import os
import pathlib
import subprocess
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[1]
BACKEND = REPO / "backend"
SCANNED = [REPO / "main.py", REPO / "config.py"] + sorted(
    p for d in ("backend", "tools", "tests") for p in (REPO / d).rglob("*.py")
    if "__pycache__" not in p.parts)
# Flat names from before backend/ was split into packages: backend/ and
# backend/services/ sat on sys.path, so these imported bare. The files are gone
# from those places now, so the names are frozen here rather than read from disk.
LEGACY_TOP = {
    "services", "input_source", "keyboard_input",
    "commands", "controls",
    "toyota_poll_service", "can_service", "tpms_service", "racebox_service",
    "sim_sensor_service", "replay_service",
    "telemetry_bus", "state_store",
    "sensor_catalog", "sensor_profiles", "thresholds",
    "drive_store", "local_csv_logger",
    "lap_timing_service", "track_profile_service", "timers", "stintstats", "stopdetect",
    "verdict", "display_state", "overlay_manager", "inbox", "modules", "chart_service",
    "projection", "driver_manager", "diag", "ackflash", "fonts", "ui_settings",
}
# Top-level names a project import must never start with: today's packages
# (they live under backend.) plus the legacy flat names. secrets_local is the
# one deliberate fallback (config.py).
LOCAL_TOP = ({p.stem for p in BACKEND.glob("*.py")}
             | {p.name for p in BACKEND.iterdir() if p.is_dir() and not p.name.startswith("__")}
             | LEGACY_TOP
             ) - {"__init__", "secrets_local"}
ENV = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}


def _imports(path):
    """(line, module) for every absolute import in the file, including the
    ones inside functions — a lazy import breaks only when it runs."""
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.lineno, node.module


def _flagged(path):
    return [(line, mod) for line, mod in _imports(path) if mod.split(".")[0] in LOCAL_TOP]


def test_backend_modules_imported_with_backend_prefix():
    bad = [f"{f.relative_to(REPO)}:{line} {mod}" for f in SCANNED for line, mod in _flagged(f)]
    assert bad == []


@pytest.mark.parametrize("stale", ["sensor_catalog", "services.telemetry_bus",
                                   "input_source", "commands"])
def test_guard_flags_pre_package_flat_imports(tmp_path, stale):
    # The files these names pointed at moved into packages, so they are gone
    # from backend/ — the guard must still know them, or a stale lazy import
    # slips through and fails only when that code runs on the car.
    probe = tmp_path / "probe.py"
    probe.write_text(f"def f():\n    from {stale} import x\n")
    assert _flagged(probe) == [(2, stale)]


def test_main_imports_cleanly_without_backend_on_sys_path():
    code = ("import sys, main\n"
            "bad = [p for p in sys.path if p.rstrip('/').endswith('/backend')]\n"
            f"dup = sorted(m for m in sys.modules if m.split('.')[0] in {sorted(LOCAL_TOP)!r})\n"
            "print(bad, dup)")
    r = subprocess.run([sys.executable, "-c", code], cwd=REPO, env=ENV,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().splitlines()[-1] == "[] []"


@pytest.mark.parametrize("tool", ["drive_record", "toyota_poll_probe",
                                  "toyota_speed_bench", "render_menu"])
def test_tool_scripts_still_start(tool):
    r = subprocess.run([sys.executable, str(REPO / "tools" / f"{tool}.py"), "--help"],
                       cwd=REPO, env=ENV, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr


PACKAGES = ("inputs", "controls", "data_sources", "data_bus", "channels", "cars",
            "recording", "kafka", "stint", "dash", "tracks", "timing", "sessions", "app", "menu", "modes", "screens", "gps")


@pytest.mark.parametrize("package", PACKAGES)
def test_package_exists(package):
    assert (BACKEND / package / "__init__.py").is_file()


def test_no_loose_modules_in_backend():
    # secrets_local.py may sit here on the car (gitignored) — config.py reads it.
    loose = sorted(p.name for p in BACKEND.glob("*.py") if p.name != "secrets_local.py")
    assert loose == ["__init__.py"]


def test_services_package_is_gone():
    assert not list((BACKEND / "services").glob("*.py"))


def test_commands_module_is_split_by_its_readers():
    # Module-menu rules next to the modules, the takeover rule next to the
    # levels, pit-wall command routing inside the control center.
    import importlib
    assert not (BACKEND / "controls" / "commands.py").exists()
    menu = importlib.import_module("backend.dash.module_menu")
    assert callable(menu.menu_action) and callable(menu.gauge_menu_should_close)
    from backend.viewmodels.levels import takeover_ok_consumes
    from backend.controls.controls import route_extra_command
    assert callable(takeover_ok_consumes) and callable(route_extra_command)
