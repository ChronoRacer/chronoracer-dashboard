#!/usr/bin/env python3
"""
walk_menu.py — drive the REAL app through every screen and save a screenshot
of each step: the actual gauge dash (DashViewModel), the actual screens
(backend/menu/screens), the actual lap timer fed with simulated GPS laps, demo
tracks and sessions.

Offscreen, in a throw-away directory: no hardware, no device file touched,
backend/app/bootstrap.py is not run. For reviewing the main-menu work.

    ./venv/bin/python tools/walk_menu.py OUT_DIR

Writes OUT_DIR/NN_name.png and OUT_DIR/walk.json (step, title, what was pressed).
"""
import argparse
import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

SAMPLE_VALUES = {"rpm": 3420.0, "speed": 112.0, "coolant_temp": 92.0, "oil_temp": 101.0,
                 "fuel_l": 31.4, "hv_battery_soc": 61.0, "intake_temp": 24.0, "throttle": 38.0,
                 "accel_pedal": 46.0, "steering_angle": -12.5, "accel_lat": 3.1, "accel_long": 1.2,
                 "battery_voltage": 14.1, "ambient_temp": 15.0, "engine_load": 52.0}

LAYOUTS = [
    ("Jazda", [{"module": 2, "config": {"sensorKey": "speed"}}, {"module": 8, "config": {}},
               {"module": 4, "config": {"sensors": ["rpm", "coolant_temp", "oil_temp", "fuel_l"]}}]),
    ("Silnik", [{"module": 1, "config": {"sensorKey": "coolant_temp"}},
                {"module": 3, "config": {"sensorKeyA": "rpm", "sensorKeyB": "engine_load"}},
                {"module": 5, "config": {"sensors": ["oil_temp", "intake_temp", "throttle", "accel_pedal",
                                                     "battery_voltage", "hv_battery_soc"]}}]),
    ("Wyścig", [{"module": 2, "config": {"sensorKey": "speed"}},
                {"module": 4, "config": {"sensors": ["rpm", "coolant_temp", "oil_temp", "fuel_l"]}},
                {"module": 2, "config": {"sensorKey": "coolant_temp"}}]),
    # The "Default" layout most profiles in the car have: one gauge, race info, four gauges.
    ("Domyślny", [{"module": 1, "config": {"sensorKey": "coolant_temp"}}, {"module": 2, "config": {"sensorKey": "speed"}},
                  {"module": 4, "config": {"sensors": ["rpm", "coolant_temp", "oil_temp", "fuel_l"]}}]),
]


class NoRestart:
    def restart(self):
        print("[walk] (restart requested — not done in the walk)")


def densify(track, spacing_m):
    """The track's centre line as points every `spacing_m` metres, closed."""
    from backend.tracks import geo
    proj = geo.LocalProjection(track.centerline[0])
    xy = [proj.to_xy(p) for p in track.centerline] + [proj.to_xy(track.centerline[0])]
    cum = geo.cumulative_lengths(xy)
    n = int(cum[-1] / spacing_m)
    return [proj.to_latlon(geo.point_at(xy, cum, i * spacing_m)) for i in range(n)], cum[-1]


def main(argv=None):
    p = argparse.ArgumentParser(description="Walk the real app menu offscreen and save screenshots.")
    p.add_argument("out_dir")
    args = p.parse_args(argv)
    out = Path(args.out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)

    from PySide6.QtCore import QEventLoop, QObject, QTimer
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickWindow  # noqa: F401 — rootObjects() as QQuickWindow

    _app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])   # keeps the application alive
    from backend.dash.fonts import register_fonts
    register_fonts(str(REPO))

    work = Path(tempfile.mkdtemp(prefix="walk_menu_"))
    os.chdir(work)                                # every cwd-relative device file lands here
    for d in ("obd_logs", "tracks", "state"):
        (work / d).mkdir(parents=True)

    from backend.app.bootstrap import button_takers, context_properties
    from backend.dash.operator_messages import COMMAND_TOPIC, UNTIL_CLEARED, Clear, ClearAll, Show
    from backend.dash.viewmodels.alarms import AlarmsViewModel
    from backend.dash.viewmodels.operator_messages import OperatorMessagesViewModel
    from backend.dash.viewmodels.dash import DashViewModel
    from backend.dash.viewmodels.gps import GpsViewModel
    from backend.dash.viewmodels.timing import TimingViewModel
    from backend.app.options import OPTIONS
    from backend.app.wiring import build_menu
    import config
    from backend.cars.catalog import CarCatalog
    from backend.cars.profile import load_profile
    from backend.cars.selection import JsonCarSelection
    from backend.channels.registry import ChannelRegistry
    from backend.dash.driver_manager import DriverManager
    from backend.dash.sensor_alarms import SensorAlarms
    from backend.data_bus.state_store import StateStore
    from backend.data_bus.telemetry_bus import TelemetryBus
    from backend.data_sources.racebox_service import RaceBoxService
    from backend.data_sources.toyota_poll_service import poll_channels
    from backend.recording.drive_store import DriveStore
    from backend.sessions.model import SessionInfo
    from backend.menu.viewmodel import MenuViewModel
    from tools.make_menu_scenarios import TRACKS, demo_track

    # ── the car side, as main() builds it ────────────────────────────────────
    bus = TelemetryBus()
    store = StateStore(bus)
    car = load_profile("corolla_hev", root=str(REPO), limits_path=str(work / "car_limits.json"))
    owner = {k: "toyota_poll" for k in poll_channels()} | {k: "racebox" for k in RaceBoxService.channels(None)}
    registry = ChannelRegistry(car, set(owner), owner)
    sensor_alarms = SensorAlarms(bus, registry.thresholds())
    dm = DriverManager()
    for name, slots in LAYOUTS:
        dm.add_config(None, name, slots)
    dm.delete_config(None, 0)                      # the generic "Default" layout
    dm.set_active_config(None, 0)
    dm.create_driver("Ola")
    alarms = AlarmsViewModel(sensor_alarms)
    operator_messages = OperatorMessagesViewModel(bus)
    dash = DashViewModel(bus, store, sensor_alarms, dm, registry=registry,
                         consume_button=button_takers(alarms.consume_button, operator_messages.consume_button),
                         can_recall_alarms=alarms.can_recall,
                         recall_alarms=alarms.recall)
    gps = GpsViewModel(bus)

    # ── demo data: older sessions, tracks ────────────────────────────────────
    db = work / "obd_logs" / "drives.db"
    now = time.time()
    t = [now - 2 * 86400]
    seed_bus = TelemetryBus()
    seed = DriveStore(seed_bus, str(db), car="corolla_hev", trigger_topic=None, clock=lambda: t[0], flush_secs=0.01)
    seed.start()
    seed.begin(SessionInfo("drive", "corolla_hev"))
    t[0] += 3725
    seed.end()
    t[0] = now - 86400 + 3600
    seed.begin(SessionInfo("race", "corolla_hev", "tor-poznan", "Tor Poznań"))
    for lap, (lt, s) in enumerate([(108.02, [33.10, 41.88, 33.04]), (102.31, [31.24, 40.00, 31.07]),
                                   (103.90, [31.60, None, None]), (102.95, [31.40, 40.35, 31.20])], 1):
        t[0] += lt
        seed_bus.publish("event/lap_completed", {"lap_num": lap, "lap_time": lt, "sectors": s,
                                                 "valid": None not in s, "best_lap_time": 102.31})
    t[0] += 60
    seed.end()
    time.sleep(0.2)
    seed.stop()

    drives = DriveStore(bus, str(db), car="corolla_hev", channels=registry.catalog(), trigger_topic=None,
                        flush_secs=0.05)
    drives.start()
    menu = build_menu(bus=bus, dash=dash, alarms=alarms, driver_manager=dm, registry=registry, state_store=store, car_id="corolla_hev", car_name=car.name, channel_sources=owner,
                        root=str(work), cfg={"TRACK_PROFILES_DB": "tracks/track_profiles.db",
                                             "DRIVE_DB_PATH": "obd_logs/drives.db", "GPS_MIN_LAP_TIME": 10.0,
                                             "GPS_CROSSING_COOLDOWN": 15.0, "TRACK_GATE_LENGTH_M": 30.0,
                                             **{o.key: getattr(config, o.key) for o in OPTIONS}},
                        recorders=[drives], catalog=CarCatalog(str(REPO)),
                        selection=JsonCarSelection(str(work / "car_selection.json")), restarter=NoRestart(),
                        operator_messages=operator_messages)
    for track in TRACKS:
        menu.tracks.save(track)

    gps_now = [0.0]
    menu_vm = MenuViewModel(menu.navigator)
    timing = TimingViewModel(bus, clock=lambda: gps_now[0])
    dash.set_editable(False)

    engine = QQmlApplicationEngine()
    engine.addImportPath(str(REPO / "frontend"))
    warnings = []
    engine.warnings.connect(lambda errs: warnings.extend(e.toString() for e in errs))
    ctx = engine.rootContext()
    for name, obj in context_properties(dash=dash, alarms=alarms, gps=gps, menu=menu_vm, timing=timing,
                                        operator_messages=operator_messages).items():
        ctx.setContextProperty(name, obj)
    engine.load(str(REPO / "frontend" / "DashWindow.qml"))
    win = engine.rootObjects()[0]
    splash = win.findChild(QObject, "splash")
    if splash is not None:
        splash.setProperty("visible", False)
    win.resize(1280, 400)
    win.show()

    def publish_values():
        for key, value in SAMPLE_VALUES.items():
            bus.publish(f"sensor/{key}", value)
        bus.publish("sensor/gps_latitude", TRACKS[0].centerline[40][0])
        bus.publish("sensor/gps_longitude", TRACKS[0].centerline[40][1])

    def pump(ms):
        loop = QEventLoop()
        QTimer.singleShot(ms, loop.quit)
        loop.exec()

    steps = []

    def press(*actions):
        for a in actions:
            menu_vm.input_action(a)
            pump(15)

    def shot(name, note=""):
        publish_values()
        dash.update_data()
        pump(450)
        path = out / f"{len(steps) + 1:02d}_{name}.png"
        win.grabWindow().save(str(path))
        snap = menu.navigator.snapshot()
        steps.append({"file": path.name, "title": " › ".join(snap["crumbs"]), "note": note,
                      "kind": snap["base"]["kind"] if snap["base"] else None,
                      "overlay": snap["overlay"]["kind"] if snap["overlay"] else None,
                      "toast": snap["toast"]["text"] if snap["toast"] else None})
        print(f"[walk] {path.name}: {steps[-1]['title']}  {note}")

    def operator(*commands):
        """The operator's flags and messages, as the Kafka reader puts them on the bus."""
        for command in commands:
            bus.publish(COMMAND_TOPIC, command)
        operator_messages.tick()
        pump(15)

    def let_toast_go():
        pump(2700)                                   # toasts last 2.5 s; don't carry one into the next shot

    def type_over(text):
        for _ in range(len(menu.navigator.snapshot()["base"]["text"])):
            press("text:backspace")
        for ch in text:
            press("text:space" if ch == " " else f"text:{ch}")

    def select(text):
        """Move the cursor to the menu item / list row whose label contains `text`."""
        for _ in range(40):
            base = menu.navigator.snapshot()["base"]
            entries = base.get("items") or base.get("rows") or []
            labels = [e.get("label") or " ".join(e.get("cells", {}).values()) for e in entries]
            i = base.get("index", -1)
            if 0 <= i < len(labels) and text.lower() in labels[i].lower():
                return
            press("Down")
        raise RuntimeError(f"no item with {text!r} on {base.get('title')}")

    def home_tile(i):
        cur = menu.navigator.snapshot()["base"]["index"]
        press(*["Right"] * ((i - cur) % 6))
        press("OK")

    def drive_gps(points, speed_ms):
        dt = 0.04
        for i, (lat, lon) in enumerate(points):
            gps_now[0] += dt
            bus.publish("event/gps_sample", {"itow_ms": int(gps_now[0] * 1000), "lat": lat, "lon": lon,
                                             "speed_kmh": speed_ms * 3.6, "heading_deg": 0.0, "fix": True,
                                             "sats": 15, "hacc_m": 0.6})
            if i % 25 == 0:
                bus.publish("sensor/gps_latitude", lat)
                bus.publish("sensor/gps_longitude", lon)
        pump(50)

    def step(fn):
        try:
            fn()
        except Exception:
            traceback.print_exc()
            print(f"[walk] step {fn.__name__} failed — continuing")

    # ── the walk ─────────────────────────────────────────────────────────────
    def home():
        shot("menu", "start aplikacji: menu główne, nic nie jedzie i nic się nie zapisuje")

    def drive():
        home_tile(0)
        shot("jazda", "tryb Jazda: układ kierowcy (prędkość, mapa, cztery zegary); ↑↓ zmienia układ")
        press("Down")
        shot("jazda_uklad_2", "↓ — następny układ (Silnik); edycji zegarów w trybie nie ma")
        press("text:3")
        shot("jazda_uklad_3", "klawisz 3 — układ nr 3")
        press("Cancel")
        shot("jazda_zakonczyc", "ESC: pytanie o koniec, domyślnie „Nie”")
        press("Left", "OK")
        shot("menu_po_jezdzie", "po jeździe: sesja zapisana, podsumowanie")
        let_toast_go()

    def race():
        home_tile(1)
        press("Up")                                  # the last row: Tor Poznań
        shot("wyscig_wybor_toru", "Wyścig: auto z ustawień, wybór toru")
        press("OK")
        shot("wyscig_start", "tryb Wyścig: pasek okrążeń nad zegarami; czeka na linię start/meta")
        track = menu.tracks.get("tor-poznan")
        pts, length = densify(track, 1.2)
        pre = pts[-125:]                               # 150 m before the line
        drive_gps(pre, 30.0)
        drive_gps(pts, 30.0)
        fast, _ = densify(track, 1.25)
        drive_gps(fast, 31.25)
        drive_gps(pts[:int(len(pts) * 0.45)], 30.0)
        shot("wyscig_okrazenia", "po 2 okrążeniach: okrążenie 3, ostatnie/najlepsze, delta, sektory")
        operator(Show("yellow", "Wypadek w zakręcie 3", UNTIL_CLEARED))
        shot("operator_flaga", "operator zapala żółtą flagę: kolor i jego tekst na całym ekranie zegarów")
        operator(Show("pace", "Oszczędzaj paliwo", UNTIL_CLEARED),
                 Show("box", "BOX BOX — zjedź w tym okrążeniu", 60))
        shot("operator_trzy", "trzy komunikaty: najnowszy na ekranie, starsze w pasku, najstarszy po lewej")
        operator(Clear("box"))
        shot("operator_stos", "operator gasi BOX: na ekran wraca najnowszy z paska")
        press("OK")
        shot("operator_schowane", "OK: kierowca chowa wszystko do paska i widzi zegary; niczego nie usuwa")
        operator(Show("red", "", UNTIL_CLEARED))
        shot("operator_bez_tekstu", "czerwona flaga bez tekstu: samo pole koloru; schowane zostają w pasku")
        operator(Show("safety", "", UNTIL_CLEARED), Show("checkered", "Koniec wyścigu", UNTIL_CLEARED))
        shot("operator_meta", "flaga z szachownicą z tekstem; w pasku m.in. safety car")
        operator(ClearAll())
        press("text:4")
        shot("wyscig_uklad_domyslny", "klawisz 4 — układ „Domyślny” pod paskiem")
        press("Menu")
        shot("wyscig_zakonczyc", "Tab albo ESC: pytanie o koniec wyścigu")
        press("Left", "OK")
        shot("menu_po_wyscigu", "po wyścigu: zapisane okrążenia i najlepszy czas (czasy w symulacji skrócone)")
        let_toast_go()

    def tracks():
        home_tile(2)
        shot("tory", "Tory: nagraj, lista z mapą")
        press("Up")                                  # the last row: Tor Poznań
        shot("tory_wybrany", "wybrany tor: mapa z bramkami S/M, 1, 2")
        press("OK")
        shot("tor_szczegoly", "szczegóły toru i akcje")
        press("OK")
        type_over("Tor Poznań (Przeźmierowo)")
        shot("tor_zmiana_nazwy", "zmiana nazwy z klawiatury, polskie znaki działają")
        press("Cancel")
        press("Down", "Down", "OK")
        shot("tor_usun", "usunięcie toru zawsze z pytaniem")
        press("Cancel", "Cancel")

    def record():
        press("Up", "Up")
        while menu.navigator.snapshot()["base"]["index"] != 0:
            press("Up")
        press("OK")
        shot("nagrywanie_gotowe", "Nagraj tor: czeka na OK (i na fix GPS)")
        press("OK")
        track = demo_track("Kartodrom", "kartodrom", 2)
        pts, length = densify(track, 1.0)
        drive_gps(pts[:int(len(pts) * 0.62)], 25.0)
        shot("nagrywanie", "w trakcie: ślad rośnie na mapie")
        drive_gps(pts[int(len(pts) * 0.62):] + pts[:40], 25.0)
        press("OK")
        shot("bramki_start_meta", "po przejeździe: znacznik linii start/meta (←→ przesuń, ↑↓ krok)")
        press("Right", "Right", "Right", "Right", "OK")
        press("Up", "Right", "Right", "Right", "Right", "Right", "Right", "Right", "Right", "Right", "OK")
        press("Right", "Right", "Right", "Right", "Right", "Right", "Right", "Right")
        shot("bramki_sektory", "start/meta i bramka 1 ustawione, znacznik bramki 2")
        press("OK", "Menu")
        shot("nazwa_toru", "nazwa toru: domyślna data, do zmiany z klawiatury")
        type_over("Słomczyn")
        press("OK")
        shot("tory_po_zapisie", "zapisany tor na liście")
        let_toast_go()
        press("Cancel")

    def car_screen():
        home_tile(3)
        shot("samochod", "Samochód: wybór auta tylko stąd, nigdy w trakcie jazdy")
        select("Mazda")
        press("OK")
        shot("samochod_zmiana", "zmiana auta = ponowne uruchomienie aplikacji")
        press("Cancel", "Cancel")

    def sessions():
        home_tile(4)
        shot("sesje", "Sesje: zapisane jazdy i wyścigi")
        select("Wyścig")
        press("OK")
        shot("sesja_menu", "OK na sesji: okrążenia, pliki CSV, usunięcie sesji")
        select("Dodaj pliki CSV")
        press("OK")
        shot("sesja_csv", "Dodaj pliki CSV: okrążenia i dane z czujników zapisane, ścieżki plików")
        press("OK")
        shot("sesja_csv_zapisane", "przycisk zmienia się na Usuń pliki CSV")
        press("OK")
        shot("sesja_csv_usun", "Usuń pliki CSV: pytanie, domyślnie Nie")
        press("Left", "OK")
        shot("sesja_csv_usuniete", "pliki usunięte, przycisk znów Dodaj pliki CSV, sesja została")
        select("Okrążenia")
        press("OK")
        shot("sesja", "okrążenia i sektory sesji; najlepsze wyróżnione")
        press("Cancel", "Cancel")
        select("Jazda")
        press("OK")
        shot("jazda_menu", "OK na jeździe: okrążeń brak (wyszarzone)")
        select("Usuń sesję")
        press("OK")
        shot("sesja_usun", "usunięcie sesji: pytanie, domyślnie Nie")
        press("Left", "OK")
        shot("sesja_usunieta", "sesja usunięta z listy i z bazy")
        press("Cancel")

    def settings():
        home_tile(5)
        shot("ustawienia", "Ustawienia: profil, układy, progi, tryb nocny, serwer wyścigu, opcje aplikacji")
        select("Profil")
        press("OK")
        shot("profile", "profile kierowców")
        press("Cancel")
        select("Układy")
        press("OK")
        shot("uklady", "układy zegarów aktywnego profilu")
        press("OK")
        shot("uklad_akcje", "akcje układu")
        select("Edytuj")
        press("OK")
        shot("edycja_ukladu", "edycja zegarów — tylko tutaj, nie w trakcie jazdy")
        press("OK")
        shot("edycja_ukladu_slot", "OK: wybór slotu, ↑↓ zmienia moduł")
        press("OK")
        shot("edycja_ukladu_kanaly", "OK na slocie: lista kanałów modułu, OK/ESC zamyka")
        while menu.navigator.snapshot()["base"]["kind"] == "layout_editor":
            press("Cancel")
        while menu.navigator.snapshot()["base"]["title"] != "Ustawienia":
            press("Cancel")
        let_toast_go()
        select("Progi")
        press("OK")
        shot("progi", "progi alarmów kanałów")
        select("Coolant")                         # channel labels come from the car profile (English)
        press("OK")
        shot("prog_edycja", "edycja progu: ←→ zmienia, OK zapisuje")
        press("Cancel", "Cancel")
        select("Opcje aplikacji")
        press("OK")
        shot("opcje", "Opcje aplikacji: przełączniki i wybory, uruchom ponownie")
        press("OK")
        shot("opcje_zmiana", "OK na przełączniku: zmiana czeka na restart")
        select("Wysyłka do Chronoracer co")
        press("OK")
        shot("opcje_lista", "lista wyboru, obecna wartość oznaczona")
        press("Cancel")
        select("Uruchom ponownie")
        press("OK")
        shot("opcje_restart", "Uruchomić ponownie? domyślnie Nie")
        press("OK", "Cancel", "Cancel")

    publish_values()
    pump(300)
    for fn in (home, drive, race, tracks, record, car_screen, sessions, settings):
        step(fn)

    menu.stop()
    drives.stop()
    menu_vm.stop()
    timing.stop()
    (out / "walk.json").write_text(json.dumps({"steps": steps, "qmlWarnings": sorted(set(warnings))},
                                              ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[walk] {len(steps)} screenshots in {out}; QML warnings: {len(set(warnings))}")
    del engine
    return 0


if __name__ == "__main__":
    sys.exit(main())
