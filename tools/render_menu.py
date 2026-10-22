#!/usr/bin/env python3
"""
render_menu.py — render one app-menu state (a scenario from
tools/make_menu_scenarios.py, i.e. Navigator.snapshot()) to a PNG, offscreen:
frontend/menu/MenuView.qml with a fake `menu` context property. No hardware, no backend/app/bootstrap.py.

    ./venv/bin/python tools/render_menu.py SCENARIO OUT.png [--size 1280x400]
                                            [--after-ms 400] [--strict]
    ./venv/bin/python tools/render_menu.py SCENARIO OUT.png --window [--timing race]

SCENARIO is a key of make_menu_scenarios.scenarios() (`home`, `track_detail`, …;
run that tool with no arguments for the list); --timing is a key of its TIMING
(`race`, `race_waiting`, `race_new_best`).

`--window` renders the whole frontend/DashWindow.qml instead: the REAL gauge dash
(DashViewModel with the Corolla's channels and a few sample values, in a
throw-away directory so no device file is touched), the race strip fed from
the --timing state, and the menu on top — how a drive or a race looks.
`--strict` exits 2 when QML reported any warning (the PNG is still written).
"""
import argparse
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))


def build_arg_parser():
    p = argparse.ArgumentParser(description="Render an app-menu state to a PNG, offscreen.")
    p.add_argument("scenario", help="a key of make_menu_scenarios.scenarios()")
    p.add_argument("out_png")
    p.add_argument("--size", default="1280x400")
    p.add_argument("--after-ms", type=int, default=400, dest="after_ms")
    p.add_argument("--strict", action="store_true")
    p.add_argument("--window", action="store_true", help="render frontend/DashWindow.qml with the real dash")
    p.add_argument("--timing", default=None, help="race-strip state, a key of make_menu_scenarios.TIMING (with --window)")
    return p


SAMPLE_VALUES = {"rpm": 3420.0, "speed": 112.0, "coolant_temp": 92.0, "oil_temp": 101.0,
                 "fuel_litres": 31.4, "hv_battery_soc": 61.0, "intake_temp": 24.0, "throttle": 38.0,
                 "accel_pedal": 46.0, "steering_angle": -12.5, "accel_lat": 3.1, "accel_long": 1.2,
                 "battery_voltage": 14.1, "ambient_temp": 15.0, "engine_load": 52.0}


def _render_window(args, state, width, height):
    """The whole window with the real DashViewModel, offscreen (see --window)."""
    import os
    import tempfile
    from PySide6.QtCore import Property, QObject, QTimer, Signal, Slot
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow  # noqa: F401 — so rootObjects() come back as QQuickWindow

    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    from backend.dash.fonts import register_fonts
    register_fonts(str(REPO))
    os.chdir(tempfile.mkdtemp(prefix="render_shell_"))          # DriverManager & co. write cwd-relative files

    from backend.app.bootstrap import context_properties
    from backend.viewmodels.alerts import AlertsViewModel
    from backend.viewmodels.dash import DashViewModel
    from backend.viewmodels.gps import GpsViewModel
    from backend.viewmodels.race_info import RaceInfoViewModel
    from backend.cars.profile import load_profile
    from backend.channels.registry import ChannelRegistry
    from backend.dash.chart_service import ChartDataService
    from backend.dash.driver_manager import DriverManager
    from backend.dash.overlay_manager import OverlayManager
    from backend.data_bus.state_store import StateStore
    from backend.data_bus.telemetry_bus import TelemetryBus
    from backend.data_sources.toyota_poll_service import poll_channels
    from backend.stint.timers import RaceTimer, StintTimer

    bus = TelemetryBus()
    store = StateStore(bus)
    car = load_profile("corolla_hev", root=str(REPO), limits_path="car_limits.json")
    registry = ChannelRegistry(car, poll_channels())
    overlay, dm, chart_service = OverlayManager(bus, registry.thresholds()), DriverManager(bus), ChartDataService(bus)
    alerts = AlertsViewModel(bus, store, overlay, chart_service, registry,
                             dashboard_level=lambda: dash.dashboardLevel,
                             active_profile=lambda: dash.activeProfileName,
                             request_display_publish=lambda: dash._schedule_display_publish())
    dash = DashViewModel(bus, store, overlay, dm, chart_service, registry=registry,
                         consume_button=alerts.consume_button,
                         recall_warning_pending=alerts.recall_warning_pending,
                         recall_warning=alerts.recall_warning,
                         alerts_snapshot=alerts.snapshot,
                         stint_started=lambda: race_info.stintStarted,
                         on_stop_entered=alerts.stop_entered)
    gps = GpsViewModel(bus)
    race_info = RaceInfoViewModel(RaceTimer(bus), StintTimer(bus), bus, state_dir=str(REPO / "state"),
                                  fuel=lambda: dash.fuelMain,
                                  lap_times=lambda: gps.gpsLapTimes)
    for key, value in SAMPLE_VALUES.items():
        bus.publish(f"sensor/{key}", value)

    class FakeMenu(QObject):
        stateChanged = Signal()

        def __init__(self, s):
            super().__init__()
            self._s = s

        @Property("QVariantMap", notify=stateChanged)
        def state(self):
            return self._s

        @Slot(str)
        def input(self, action):
            pass

    from tools.make_menu_scenarios import TIMING
    timing_state = TIMING[args.timing] if args.timing else {}

    def _prop(name, kind):
        return Property(kind, lambda self: timing_state.get(name), constant=True)

    FakeTiming = type("FakeTiming", (QObject,), {
        "armed": _prop("armed", bool), "trackName": _prop("trackName", str), "lap": _prop("lap", int),
        "sectorCount": _prop("sectorCount", int), "lapTimeText": _prop("lapTimeText", str),
        "lastLapText": _prop("lastLapText", str), "bestLapText": _prop("bestLapText", str),
        "deltaText": _prop("deltaText", str), "newBest": _prop("newBest", bool),
        "sectors": _prop("sectors", "QVariantList")})

    engine = QQmlApplicationEngine()
    engine.addImportPath(str(REPO / "frontend"))
    warnings = []
    engine.warnings.connect(lambda errs: warnings.extend(errs))
    menu, timing = FakeMenu(state), FakeTiming()
    ctx = engine.rootContext()
    for name, obj in context_properties(dash=dash, alerts=alerts, gps=gps, race_info=race_info,
                                        menu=menu, timing=timing).items():
        ctx.setContextProperty(name, obj)
    dash.set_app_engine(engine)
    engine.load(str(REPO / "frontend" / "DashWindow.qml"))
    if not engine.rootObjects():
        print("[render_menu] frontend/DashWindow.qml did not load", file=sys.stderr)
        return 1
    win = engine.rootObjects()[0]
    splash = win.findChild(QObject, "splash")
    if splash is not None:
        splash.setProperty("visible", False)
    win.resize(width, height)
    win.show()
    dash._apply_profile()
    out = Path(args.out_png)
    out.parent.mkdir(parents=True, exist_ok=True)
    ok = {"v": True}

    def grab():
        try:
            dash.update_data()
            if not win.grabWindow().save(str(out)):
                ok["v"] = False
        except Exception as e:
            print(f"[render_menu] grab failed: {e}", file=sys.stderr)
            ok["v"] = False
        finally:
            app.quit()

    QTimer.singleShot(max(args.after_ms, 1500), grab)
    app.exec()
    for e in warnings:
        print("[qml]", e.toString(), file=sys.stderr)
    if not ok["v"]:
        return 1
    return 2 if args.strict and warnings else 0


def main(argv=None):
    args = build_arg_parser().parse_args(argv)
    width, _, height = args.size.lower().partition("x")
    width, height = int(width), int(height)
    from tools.make_menu_scenarios import scenarios
    state = scenarios()[args.scenario]
    args.out_png = str(Path(args.out_png).resolve())
    if args.window:
        return _render_window(args, state, width, height)

    from PySide6.QtCore import Property, QObject, QTimer, QUrl, Signal, Slot
    from PySide6.QtGui import QColor, QGuiApplication
    from PySide6.QtQuick import QQuickView

    app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    from backend.dash.fonts import register_fonts
    register_fonts(str(REPO))

    class FakeMenu(QObject):
        stateChanged = Signal()

        def __init__(self, s):
            super().__init__()
            self._s = s

        @Property("QVariantMap", notify=stateChanged)
        def state(self):
            return self._s

        @Slot(str)
        def input(self, action):
            pass

    menu = FakeMenu(state)
    view = QQuickView()
    view.engine().addImportPath(str(REPO / "frontend"))
    view.setColor(QColor("#0A0E14"))
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.rootContext().setContextProperty("menu", menu)
    warnings = []
    view.engine().warnings.connect(lambda errs: warnings.extend(errs))
    view.setSource(QUrl.fromLocalFile(str(REPO / "frontend" / "menu" / "MenuView.qml")))
    view.resize(width, height)
    if view.status() == QQuickView.Status.Error:
        for e in view.errors():
            print("[render_menu] QML error:", e.toString(), file=sys.stderr)
        return 1

    out = Path(args.out_png)
    out.parent.mkdir(parents=True, exist_ok=True)
    ok = {"v": True}

    def grab():
        if not view.grabWindow().save(str(out)):
            print(f"[render_menu] failed to save {out}", file=sys.stderr)
            ok["v"] = False
        app.quit()

    view.show()
    QTimer.singleShot(args.after_ms, grab)
    app.exec()
    for e in warnings:
        print("[qml]", e.toString(), file=sys.stderr)
    if not ok["v"]:
        return 1
    return 2 if args.strict and warnings else 0


if __name__ == "__main__":
    sys.exit(main())
