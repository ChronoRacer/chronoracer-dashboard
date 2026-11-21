import os

from PySide6.QtCore import QMetaObject, Qt, Q_ARG
from PySide6.QtWidgets import QApplication
from PySide6.QtQml import QQmlApplicationEngine

import config

from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_bus.state_store import StateStore
from backend.dash.overlay_manager import OverlayManager
from backend.dash.driver_manager import DriverManager
from backend.viewmodels.alerts import AlertsViewModel
from backend.viewmodels.connectivity import ConnectivityViewModel
from backend.viewmodels.dash import DashViewModel
from backend.viewmodels.gps import GpsViewModel
from backend.viewmodels.operator_messages import OperatorMessagesViewModel
from backend.kafka import uplink as kafka_uplink
import logging

log = logging.getLogger(__name__)


ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _clear_qt_location_cache():
    """Remove any stale Qt Location providers cache that could override plugin settings."""
    import shutil
    home = os.path.expanduser("~")
    candidates = [
        os.path.join(home, ".cache", "QtLocation"),
        os.path.join(home, ".cache", "qt", "QtLocation"),
        os.path.join(home, ".local", "share", "QtLocation"),
    ]
    for d in candidates:
        if os.path.isdir(d):
            shutil.rmtree(d, ignore_errors=True)


# Set by run() to the service-cleanup closure; called on quit.
_service_cleanup = None


def context_properties(*, dash, alerts, gps, menu, timing, connectivity=None, operator_messages=None):
    """The names QML reads the view models and bridges by. `connectivity`
    (the Wi-Fi and link dots) and `operator_messages` (the operator's flags
    and messages) are optional: without them the dash shows the dots off and
    no messages."""
    out = {"dash": dash, "alerts": alerts, "gps": gps, "menu": menu, "timing": timing}
    if connectivity is not None:
        out["connectivity"] = connectivity
    if operator_messages is not None:
        out["operatorMessages"] = operator_messages
    return out


def show_dash_window(win, screen, *, windowed: bool) -> None:
    """Put the dash window on screen. In the car it fills `screen` (the
    panel) and has no frame; without a screen it stays hidden. On a desk
    (`windowed`, config.DASH_WINDOWED) it is an ordinary window of its own
    size, with a title bar to move it next to a browser."""
    if windowed:
        win.setFlags(Qt.Window)
        win.show()
    elif screen is not None:
        win.setScreen(screen)
        win.showFullScreen()


def button_takers(*takers):
    """One consume_button out of several: a press goes to the first that takes
    it. The order is the priority on screen, the car's own alarm before the
    operator's messages."""
    return lambda button: any(take(button) for take in takers)


def run(argv):
    # ── CLI flags ─────────────────────────────────────────────────────────────
    # Simulation has been removed entirely: the app always runs on real hardware
    # (real CAN → Picos, TPMS, GNSS and OBD). No fake/simulated data is ever
    # produced. The legacy --sim / --real-gps flags are accepted but ignored.

    from backend.app.logsetup import setup_logging
    setup_logging()
    _clear_qt_location_cache()

    # ── Qt application ────────────────────────────────────────────────────────
    app = QApplication(argv)
    from backend.dash.fonts import register_fonts
    log.info("[fonts] %s", register_fonts(ROOT))

    # ── Service layer ─────────────────────────────────────────────────────────
    bus = TelemetryBus()
    state_store = StateStore(bus)

    # Alarm thresholds arrive once the car's sources are known (registry below).
    overlay_manager = OverlayManager(bus, {})

    # Everything the app writes while it runs goes to one directory
    # (backend/app/state_dir.py); files still loose in the root are moved there.
    from backend.app.state_dir import prepare_state_dir, state_path
    state_dir = prepare_state_dir(ROOT, config.STATE_DIR)

    driver_manager = DriverManager(bus, path=state_path(state_dir, "driver_profiles.json"))

    # ── Chronoracer ingest: every reading as Avro to the race Kafka ────────────
    # The producer needs the Auth0 client secret: from the environment, or
    # read from Secret Manager with the car service account key, retried in
    # the background while the car has no network (backend/kafka/uplink.py).
    # A missing secret or a bad setting must not take the dash down: the car
    # still drives, it just does not report to Chronoracer.
    kafka_service = None
    if config.KAFKA_ENABLED:
        kafka_service = kafka_uplink.from_config(bus, config)
        if kafka_service is not None:
            kafka_service.start()

    # ── Acquisition: the car profile (cars/<car>.json) says which data sources
    # run; each announces the channels it publishes. RaceBox (GPS) is a
    # profile source too, still switchable off with RACEBOX_ENABLED. Which
    # car: the driver's choice on
    # the car screen (car_selection.json), unless CAR_PROFILE says otherwise.
    from backend.cars.catalog import CarCatalog
    from backend.cars.profile import load_profile
    from backend.cars.selection import JsonCarSelection, resolve_car
    from backend.cars.sources import start_sources
    root = ROOT
    cfg = {k: getattr(config, k) for k in dir(config) if k.isupper()}
    car_catalog = CarCatalog(root)
    car_selection = JsonCarSelection(state_path(state_dir, config.CAR_SELECTION_PATH))
    env_car = os.environ.get("CAR_PROFILE")
    car_id = resolve_car(env_car, car_selection.load(), config.CAR_PROFILE, car_catalog)
    car_pinned = bool(env_car) and car_id == env_car     # the environment decided: the menu can't change it
    car = load_profile(car_id, root=root,
                       limits_path=state_path(state_dir, config.CAR_LIMITS_PATH))
    log.info(f"[car] {car.name} (cars/{car_id}.json)")
    sources = start_sources(car, bus, cfg)

    # One list of this car's channels, scales and limits for every consumer.
    from backend.channels.registry import ChannelRegistry, migrate_sensor_profiles
    migrate_sensor_profiles(state_path(state_dir, "sensor_profiles.json"), car)   # once: driver edits → car_limits.json
    registry = ChannelRegistry(car, sources.available, sources.owner)
    overlay_manager.update_profiles(registry.thresholds())

    # Local CSV logger: dumps every live channel (StateStore) to disk every 5 s.
    # Runs in-process so it shares the one OBD stream — no serial-port contention,
    # works alongside the dashboard. See obd_logs/obd_full_log.csv.
    csv_logger = None
    if config.CSV_LOG_ENABLED:
        from backend.recording.local_csv_logger import LocalCsvLoggerService
        csv_logger = LocalCsvLoggerService(
            state_store,
            os.path.join(ROOT, "obd_logs", "obd_full_log.csv"),
            period=config.CSV_LOG_PERIOD,
        )
        csv_logger.start()

    # Session records — written only between entering a drive/race and leaving
    # it (the modes start and end them through the SessionManager):
    # the full-rate SQLite record (every value, raw car reply, laps) and, for
    # test drives, every sensor sample in a CSV per session.
    session_recorders = []
    raw_recorder = None
    if config.RAW_SAMPLE_LOG:
        from backend.recording.raw_sample_recorder import RawSampleRecorder
        raw_recorder = RawSampleRecorder(bus, os.path.join(root, "obd_logs"))
        raw_recorder.start()
        session_recorders.append(raw_recorder)
    drive_store = None
    if config.DRIVE_STORE_ENABLED:
        from backend.recording.drive_store import DriveStore
        drive_store = DriveStore(bus, os.path.join(root, config.DRIVE_DB_PATH), car=car_id,
                                 channels=registry.catalog(), trigger_topic=None)
        drive_store.start()
        session_recorders.append(drive_store)

    # ── QML engine ────────────────────────────────────────────────────────────
    engine = QQmlApplicationEngine()
    # Alarms, flags, the takeover and the inbox. Built before the
    # dash it reads from: its lambdas only run from DashViewModel methods or its
    # own timer, i.e. once `dash` exists and the event loop runs. The None guards
    # cover a timer tick that lands between the constructors.
    dash = None
    alerts = AlertsViewModel(bus, state_store, overlay_manager, registry,
                             dashboard_level=lambda: dash.dashboardLevel if dash is not None else 1,
                             active_profile=lambda: dash.activeProfileName if dash is not None else "",
                             inbox_path=state_path(state_dir, "inbox.json"))
    # The operator's flags and messages (Kafka `event` → bus → here). OK or
    # Cancel answers the car's own alarm first, then hides these.
    operator_messages = OperatorMessagesViewModel(bus)
    dash = DashViewModel(bus, state_store, overlay_manager, driver_manager,
                         registry=registry,
                         consume_button=button_takers(alerts.consume_button, operator_messages.consume_button),
                         recall_warning_pending=alerts.recall_warning_pending,
                         recall_warning=alerts.recall_warning,
                         ui_settings_path=state_path(state_dir, "ui_settings.json"))
    # The status bar's dots: Wi-Fi (probed on a worker thread) and the
    # Chronoracer link (None when KAFKA_ENABLED=0: the dot stays off).
    connectivity = ConnectivityViewModel(kafka_service=kafka_service)
    connectivity.start()
    gps = GpsViewModel(bus)
    # The app menu: main menu, drive/race modes, tracks, car, sessions,
    # settings (backend/app/wiring.py). Starts on the main menu; nothing runs
    # or records until the driver enters a mode.
    from backend.app.restart import ExecRestarter
    from backend.app.timing_bridge import TimingBridge
    from backend.app.wiring import build_menu
    from backend.menu.bridge import MenuBridge
    restarter = ExecRestarter(lambda: _service_cleanup and _service_cleanup())
    menu = build_menu(bus=bus, dash=dash, alerts=alerts, driver_manager=driver_manager, registry=registry,
                        state_store=state_store, car_id=car_id, car_name=car.name,
                        channel_sources=sources.owner, root=root, cfg=cfg,
                        recorders=session_recorders, catalog=car_catalog, selection=car_selection,
                        restarter=restarter, car_pinned=car_pinned, operator_messages=operator_messages)
    menu_bridge = MenuBridge(menu.navigator)
    timing_bridge = TimingBridge(bus)
    dash.set_editable(False)

    # Register context properties before loading any QML
    engine.addImportPath(os.path.join(root, "frontend"))        # QML modules: frontend/{common,dash,menu}
    for name, obj in context_properties(dash=dash, alerts=alerts, gps=gps, menu=menu_bridge, timing=timing_bridge,
                                        connectivity=connectivity,
                                        operator_messages=operator_messages).items():
        engine.rootContext().setContextProperty(name, obj)

    # Load the (only) window: the car dashboard.
    dash_qml = os.path.join(ROOT, "frontend", "DashWindow.qml")
    engine.load(dash_qml)
    if not engine.rootObjects():
        log.error("frontend/DashWindow.qml not loaded")
        return -1
    dash_win = engine.rootObjects()[0]

    # ── Screen assignment: bind the dashboard to the car panel ────────────────
    screens = app.screens()
    n_screens = len(screens)

    def _find_screen(name):
        """Match a QScreen by connector name / manufacturer / model (ci substring)."""
        if not name:
            return None
        want = name.lower()
        for s in screens:
            fields = (s.name(), s.manufacturer(), s.model())
            if any(want in (f or "").lower() for f in fields):
                return s
        return None

    dash_screen = _find_screen(config.DASH_SCREEN_NAME)
    # Fallback to the configured index if the panel can't be matched by name
    # (e.g. an unknown display) so the dashboard never ends up with no screen.
    if dash_screen is None and n_screens:
        dash_screen = screens[min(config.DASH_SCREEN_INDEX, n_screens - 1)]

    show_dash_window(dash_win, dash_screen, windowed=config.DASH_WINDOWED)

    log.info("[main] screens=%d | dash=%s" % (
        n_screens,
        ("in a window" if config.DASH_WINDOWED
         else "hidden" if dash_screen is None else "→ %s" % dash_screen.name()),
    ))

    # Driver controls (backend/inputs/): each configured input emits
    # actions; they're marshalled to the GUI thread and go to the screen on
    # top (the app menu decides what a key may do there).
    from backend.inputs import make_inputs
    inputs = make_inputs([n for n in config.INPUTS if n.strip()],
                         lambda a: QMetaObject.invokeMethod(menu_bridge, "input", Qt.QueuedConnection,
                                                            Q_ARG(str, a)))
    for inp in inputs:
        inp.start()

    # Single cleanup path for every service, used on normal quit
    # (os.execv). Guarded so it runs once even if both fire. Each stop is isolated
    # so one failing service can't leave the rest running.
    _cleaned = {"done": False}

    def _cleanup_services():
        if _cleaned["done"]:
            return
        _cleaned["done"] = True
        # The menu first: leaving a running drive/race ends its session, so
        # the drive store below flushes it with its end time.
        for name, svc in (
            ("menu", menu), ("menu_bridge", menu_bridge), ("timing_bridge", timing_bridge),
            ("connectivity", connectivity),
            ("inputs", type("Inputs", (), {"stop": lambda self: [i.stop() for i in inputs]})()),
            ("kafka", kafka_service), ("sources", sources),
            ("csv_logger", csv_logger), ("drive_store", drive_store), ("raw_recorder", raw_recorder),
        ):
            if svc is None:
                continue
            try:
                svc.stop()
            except Exception as e:
                log.warning(f"[shutdown] {name}.stop() failed: {e}")

    global _service_cleanup
    _service_cleanup = _cleanup_services
    app.aboutToQuit.connect(_cleanup_services)

    # SIGTERM (the launcher, `kill`, systemd) quits the event loop cleanly, so
    # services stop in order: the drive store flushes and closes its drive, the
    # Kafka producer flushes its queue. Python runs the handler at the next Python call,
    # and the dash's own timers call into Python many times a second.
    import signal
    signal.signal(signal.SIGTERM, lambda signum, frame: app.quit())

    ret = app.exec()
    _cleanup_services()
    # The QML scene goes first: freed later, at interpreter exit, it would
    # outlive the objects its bindings read (dash, menu, timing) and log
    # a TypeError for every binding as they disappear.
    del engine
    return ret
