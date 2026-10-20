# Podział `main.py` na view modele — plan wykonania

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `main.py` (2871 linii) staje się 4-linijkowym entry pointem, a jego dwie klasy stają się czterema view modelami w `backend/viewmodels/`, bez zmiany zachowania aplikacji.

**Architecture:** Każdy view model to `QObject` wystawiony do QML pod krótką nazwą (`dash`, `alerts`, `gps`, `raceInfo`). View modele nie trzymają do siebie referencji; każde powiązanie to funkcja wstrzyknięta w konstruktorze (keyword-only, z nieszkodliwym domyślnym `lambda`), więc każdy da się zbudować i przetestować osobno. Kod przenosi się 1:1; jedyne nowe linie to konstruktory, wstrzyknięcia i bootstrap.

**Tech Stack:** Python 3.12, PySide6 (QObject/Property/Slot/Signal/QTimer), QML, pytest z `QT_QPA_PLATFORM=offscreen` (fixture `qapp` w `tests/conftest.py`).

**Spec:** `docs/superpowers/specs/2026-10-19-viewmodels-split-design.md`

## Global Constraints

- Interpreter i testy: `venv/bin/python -m pytest -q --ignore=archive`. Baseline przed zmianami: `1118 passed`. Po każdym zadaniu liczba przechodzących nie może spaść, a nowe testy dochodzą.
- Gałąź robocza: `backend-names` (obecna). Commity w stylu repo: `obszar: co się zmieniło`, małymi literami, bez kropki.
- Zero zmian zachowania: te same topiki busa, ten sam zestaw kluczy `event/display_state`, te same okresy timerów (42 ms dash/alerts/gps, 100 ms raceInfo, 2 s link i cykl ostrzeżeń, 5 s sieć, 40 ms koalescencja publikacji).
- View model nie importuje innego view modelu. Dozwolone powiązania: tylko te z tabeli w spec (sekcja "Zależności między view modelami") plus to, co ten plan nazywa w blokach **Interfaces**.
- Nowe testy w podkatalogach z `__init__.py`: `tests/viewmodels/`, `tests/app/`, `tests/timing/` (wzór: `tests/kafka/`).
- Przenoszony test, który liczy katalog repo z `pathlib.Path(__file__).resolve().parents[1]`, po przeniesieniu o poziom niżej zmienia `parents[1]` na `parents[2]`.
- `race_config.json`, `ui_settings.json`, `inbox.json`, `driver_profiles.json` zostają tam, gdzie są dziś (katalog aplikacji / CWD). Ścieżka liczona z `__file__` po przeprowadzce musi dalej wskazywać katalog aplikacji.

## Review Focus

1. Przycisk z pit wall (`handle_remote_button("OK", cid)`) podczas aktywnego alarmu: alarm ma zostać potwierdzony przez `AlertsViewModel`, a `event/button_done` opublikowane z `seqBefore`/`seq`. Test w Zadaniu 5.
2. Przejęcie (pit/info), którego overlay już wygasł po 30 s: OK/Cancel na poziomie `LEVEL_NORMAL` ma je dalej zamykać (ścieżka `takeover_ok_consumes`). Test w Zadaniu 4.
3. `race_clear` z pit wall: `RaceInfoViewModel` publikuje `event/inbox_clear`, `AlertsViewModel` czyści inbox na wątku GUI. Test w Zadaniu 4.
4. `race_config.json` po przeprowadzce ma być zapisywany w katalogu aplikacji, nie w `backend/viewmodels/`. Test w Zadaniu 2.
5. Wjazd na zjazd: `DashViewModel` woła `on_stop_entered`, a `AlertsViewModel.stopChecklist` pokazuje komunikaty pit/info z 10 minut przed zatrzymaniem i pomija wiadomości wychodzące. Test w Zadaniu 4.

---

### Task 1: Parsery sekund do `backend/timing/parse.py` i baseline

**Files:**
- Create: `backend/timing/parse.py`
- Create: `tests/timing/__init__.py`, `tests/timing/test_parse.py`
- Modify: `main.py:1912-1966` (usunąć `_parse_lap_seconds`, `_parse_signed_seconds`), `main.py:2239-2534` (wywołania)

**Interfaces:**
- Produces: `parse_lap_seconds(data) -> float | None` i `parse_signed_seconds(data) -> float | None` w `backend/timing/parse.py`, ciała przeniesione 1:1 z `main.py:1912-1966`.

- [ ] **Step 1: Zapisać baseline startu aplikacji**

Run: `cd electra-racing-dashboard && (QT_QPA_PLATFORM=offscreen venv/bin/python main.py > /private/tmp/claude-501/-Users-szymonprotynski-Desktop-chrono-racer/93602bed-9689-4514-9279-0607a726ac6f/scratchpad/startup-before.log 2>&1 & pid=$!; sleep 12; kill $pid)`
Expected: w logu linia zaczynająca się od `[main] screens=`. Ten log jest wzorcem dla Zadania 6.

- [ ] **Step 2: Napisać testy parserów**

```python
# tests/timing/test_parse.py
from backend.timing.parse import parse_lap_seconds, parse_signed_seconds

def test_lap_seconds_accepts_number_and_clock_strings():
    assert parse_lap_seconds(61.5) == 61.5
    assert parse_lap_seconds("1:01.5") == 61.5
    assert parse_lap_seconds("1:00:00") == 3600.0
    assert parse_lap_seconds("abc") is None

def test_signed_seconds_honours_the_sign():
    assert parse_signed_seconds("-0:30") == -30.0
    assert parse_signed_seconds("+15") == 15.0
    assert parse_signed_seconds(None) is None
```

Jeśli ciało `_parse_lap_seconds` nie obsługuje któregoś z tych formatów, test dopasować do dzisiejszego zachowania (sprawdzić w `main.py:1912-1966`), nie odwrotnie.

- [ ] **Step 3: Uruchomić, oczekiwać ImportError**

Run: `venv/bin/python -m pytest -q tests/timing/test_parse.py`
Expected: FAIL, `No module named 'backend.timing.parse'`

- [ ] **Step 4: Utworzyć `backend/timing/parse.py`** z dwiema funkcjami przeniesionymi z `main.py` (bez wiodącego podkreślenia); w `main.py` dodać `from backend.timing.parse import parse_lap_seconds, parse_signed_seconds`, usunąć stare definicje i podmienić siedem wywołań.

- [ ] **Step 5: Testy**

Run: `venv/bin/python -m pytest -q --ignore=archive`
Expected: `1120 passed`

- [ ] **Step 6: Commit**

```bash
git add backend/timing/parse.py tests/timing main.py
git commit -m "timing: lap-time parsers live with the timing code, not in main"
```

---

### Task 2: `RaceInfoViewModel` (dzisiejszy `AdminBackend`)

**Files:**
- Create: `backend/viewmodels/__init__.py` (pusty), `backend/viewmodels/race_info.py`
- Create: `tests/viewmodels/__init__.py`, `tests/viewmodels/test_race_info.py`
- Modify: `main.py:1967-2605` (usunąć klasę), `main.py:2742-2771` (konstrukcja i `setContextProperty`)
- Modify: `frontend/dash/modules/RaceInfo.qml` (`admin.` → `raceInfo.`)
- Modify: `tests/test_main_wiring.py:136-175` (konstruktor i nazwa kontekstu)

**Interfaces:**
- Produces: `RaceInfoViewModel(race_timer: RaceTimer, stint_timer: StintTimer, bus: TelemetryBus, *, root: str, fuel: Callable[[], float] = lambda: 0.0, lap_times: Callable[[], list] = lambda: [])`. Sygnał `raceInfoChanged` (dawniej `adminStateChanged`). Wszystkie property i sloty jak w `AdminBackend`. Plik konfiguracji: `os.path.join(root, "race_config.json")`.

- [ ] **Step 1: Napisać testy**

```python
# tests/viewmodels/test_race_info.py
import pytest
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.stint.timers import RaceTimer, StintTimer
from backend.viewmodels.race_info import RaceInfoViewModel

def _vm(tmp_path, **kw):
    bus = TelemetryBus()
    return bus, RaceInfoViewModel(RaceTimer(bus), StintTimer(bus), bus, root=str(tmp_path), **kw)

def test_race_config_is_written_in_the_app_root(qapp, tmp_path):
    _, vm = _vm(tmp_path)
    vm.setRaceRemaining(100.0)
    assert (tmp_path / "race_config.json").exists()

def test_fuel_lap_average_leaves_uncertain_laps_out(qapp, tmp_path):
    laps = [{"lap_num": 4, "lap_time": 121.0, "certain": False}, {"lap_num": 3, "lap_time": 61.0},
            {"lap_num": 2, "lap_time": 59.0, "certain": True}, {"lap_num": 1, "lap_time": 60.0}]
    _, vm = _vm(tmp_path, lap_times=lambda: laps)
    assert vm._avg_lap_secs() == pytest.approx(60.0)

def test_race_position_from_the_bus_reaches_the_property(qapp, tmp_path):
    bus, vm = _vm(tmp_path)
    bus.publish("event/race_position", {"position": 3})
    for _ in range(3): qapp.processEvents()
    assert vm.positionInClass == 3
```

- [ ] **Step 2: Uruchomić, oczekiwać ImportError**

Run: `venv/bin/python -m pytest -q tests/viewmodels/test_race_info.py`
Expected: FAIL, `No module named 'backend.viewmodels'`

- [ ] **Step 3: Utworzyć `backend/viewmodels/race_info.py`**: przenieść `AdminBackend` 1:1, zmienić nazwę klasy i sygnału, zamienić `fuel_provider`/`lap_times_provider` na `fuel`/`lap_times` (keyword-only z domyślnymi), dodać `root`, ścieżkę `race_config.json` liczyć od `root`. Importy, których klasa używa (`config`, `time`, `os`, `json`, `QTimer`, `QMetaObject`, `Q_ARG`, `Qt`, parsery z Zadania 1), przenieść razem z nią.

- [ ] **Step 4: Podpiąć w `main.py`**: `race_info = RaceInfoViewModel(race_timer, stint_timer, bus, root=root, fuel=lambda: dashboard.fuelMain, lap_times=lambda: dashboard.gpsLapTimes)`; `_stint_started_provider = lambda: race_info.stintStarted`; `setContextProperty("raceInfo", race_info)`; usunąć klasę `AdminBackend` z `main.py`.

- [ ] **Step 5: `RaceInfo.qml`**: każde `admin.` → `raceInfo.` (30 wystąpień). `tests/test_main_wiring.py`: konstruktor jak wyżej, para kontekstu `("raceInfo", race_info)`; `test_fuel_lap_average_leaves_uncertain_laps_out` usunąć stamtąd (przeniesiony).

- [ ] **Step 6: Testy**

Run: `venv/bin/python -m pytest -q --ignore=archive`
Expected: `1122 passed` (−1 przeniesiony, +3 nowe). `test_window_loads_the_way_main_loads_it` zielony oznacza brak osieroconych `admin.` w QML.

- [ ] **Step 7: Commit**

```bash
git add backend/viewmodels tests/viewmodels main.py frontend/dash/modules/RaceInfo.qml tests/test_main_wiring.py
git commit -m "viewmodels: AdminBackend becomes RaceInfoViewModel, named for the one module it feeds"
```

---

### Task 3: `GpsViewModel`

**Files:**
- Create: `backend/viewmodels/gps.py`, `tests/viewmodels/test_gps.py`
- Modify: `main.py` — z `Dashboard` usunąć: stan GPS/replay/okrążeń (`__init__`, linie ok. 279-303), subskrypcje `sensor/gps_`, `event/gps_fix`, `event/lap_completed`, `event/sector_crossed`, `event/crossing_debug`, `event/replay_progress`, `event/replay_done`, `event/race_started`; property `currentLapTime` (834) i blok 1595-1910 bez części paliwowej (`fuelMain`, `fuelAux`, `_on_fuel_*`, `_emit_fuel_changed`, sygnał `fuelChanged` zostają); sygnały `currentLatChanged … lapTimingChanged`; w `update_data` linie aktualizujące `_currentLapTime`.
- Modify: `main.py` (main): konstrukcja `gps`, kontekst `"gps"`, `lap_times=lambda: gps.gpsLapTimes`; usunąć `dashboard._replay_service = ...`.
- Modify: `frontend/dash/modules/MapSlot.qml` (`dashboard.` → `gps.`, 7 wystąpień)
- Modify: `tests/test_main_wiring.py` (kontekst `("gps", gps)`)

**Interfaces:**
- Produces: `GpsViewModel(bus: TelemetryBus, *, replay_service: ReplayService | None = None)`. Sygnały: `currentLatChanged, currentLonChanged, gpsFixChanged, gpsDataChanged, gpsExtChanged, replayChanged, lapTimingChanged`. Property i sloty: wszystkie z bloku `main.py:1595-1910` oraz `currentLapTime`, z tymi samymi nazwami. Własny `QTimer` 42 ms → `tick()`, który robi tylko to, co dziś linia `self._currentLapTime = time.monotonic() - self._lapStartTs`.

- [ ] **Step 1: Napisać testy**

```python
# tests/viewmodels/test_gps.py
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.viewmodels.gps import GpsViewModel

def _pump(qapp):
    for _ in range(3): qapp.processEvents()

def test_position_from_the_bus(qapp):
    bus = TelemetryBus(); vm = GpsViewModel(bus)
    bus.publish("sensor/gps_latitude", 52.1); bus.publish("sensor/gps_longitude", 21.0)
    _pump(qapp)
    assert (vm.currentLat, vm.currentLon) == (52.1, 21.0)

def test_lap_completed_updates_the_lap_display(qapp):
    bus = TelemetryBus(); vm = GpsViewModel(bus)
    bus.publish("event/lap_completed", {"lap_num": 1, "lap_time": 61.0, "best_lap_time": 61.0})
    _pump(qapp)
    assert (vm.lapCount, vm.lastLapTime, vm.bestLapTime) == (1, 61.0, 61.0)
    assert vm.gpsLapTimes[0]["lap_num"] == 1

def test_race_started_resets_the_lap_display(qapp):
    bus = TelemetryBus(); vm = GpsViewModel(bus)
    bus.publish("event/lap_completed", {"lap_num": 3, "lap_time": 61.0}); _pump(qapp)
    bus.publish("event/race_started", {"source": "pitwall"}); _pump(qapp)
    assert (vm.lapCount, vm.gpsLapTimes) == (0, [])
```

- [ ] **Step 2: Uruchomić, oczekiwać ImportError**

Run: `venv/bin/python -m pytest -q tests/viewmodels/test_gps.py`
Expected: FAIL, `cannot import name 'GpsViewModel'`

- [ ] **Step 3: Utworzyć `backend/viewmodels/gps.py`** z kodem przeniesionym 1:1 z `Dashboard` (lista w **Files**), plus timer 42 ms.

- [ ] **Step 4: Wyciąć ten kod z `Dashboard`**, podpiąć `gps` w `main()` (kontekst, `lap_times`), `MapSlot.qml` → `gps.`, `tests/test_main_wiring.py` → kontekst `gps`.

- [ ] **Step 5: Testy**

Run: `venv/bin/python -m pytest -q --ignore=archive`
Expected: `1125 passed`

- [ ] **Step 6: Commit**

```bash
git add backend/viewmodels/gps.py tests/viewmodels/test_gps.py main.py frontend/dash/modules/MapSlot.qml tests/test_main_wiring.py
git commit -m "viewmodels: GPS, laps and replay leave Dashboard for GpsViewModel"
```

---

### Task 4: `AlertsViewModel`

**Files:**
- Create: `backend/channels/stale.py`, `backend/viewmodels/alerts.py`, `tests/viewmodels/test_alerts.py`
- Modify: `main.py` — z `Dashboard` usunąć: stan alarmów/flag/inboxu/werdyktu (`__init__` 162-180, 215-216), timer `warningTimer`, blok 451-614 (`activeWarnings` … `cycle_warnings`), `_takeover_summary`, `_recompute_verdict` (757-793), `_on_inbox_clear` (945), `stopChecklist` i `_stop_entered_ts` (986-998, 229), `post_driver_message` (1548), `ack_pending` (1583), sygnały `warningStatusChanged, flagOverlayChanged, inboxChanged, verdictChanged, takeoverAckFlashChanged`, subskrypcję `event/inbox_clear`; `_sensor_stale_after` i stałe (65-73).
- Modify: `main.py` `handle_button` (1413-1443, 1498-1500), `input_action` (880), `update_data` (712, 739-740, 747, 751-754), `_build_display_state` (1226-1227, 1242-1243).
- Modify: `main.py` (main): konstrukcja `alerts`, kontekst `"alerts"`, `build_menu(..., alerts=alerts)`.
- Modify: `backend/app/dashboard_ports.py` (`DashboardDashPort.__init__(self, dashboard, alerts)`, `ack_pending` → `self._a.ack_pending()`; `DashboardMessagesPort.__init__(self, alerts)`), `backend/app/wiring.py` (`build_menu(*, bus, dashboard, alerts, ...)`, `lambda: alerts.activeWarnings`, porty)
- Modify: `frontend/dash/DashView.qml`: `dashboard.activeWarnings`, `isWarningActive`, `hasAcknowledgedAlarms`, `hasAlarms`, `activeFlagOverlay`, `hasFlagOverlay`, `acknowledge_flag` → `alerts.…`
- Modify: fixtury w `tests/test_dashboard_controls.py`, `tests/test_dashboard_ports.py`, `tests/test_main_wiring.py`, `tests/test_review_fixes.py:67`, `tests/test_slot_restore_qml.py:78` (budują `Dashboard`; patrz Step 5).

**Interfaces:**
- Produces: `sensor_stale_after(key: str) -> float` w `backend/channels/stale.py` (z `_SENSOR_STALE_SECS = 30.0`, `_SENSOR_STALE_SECS_TPMS = 600.0`).
- Produces: `AlertsViewModel(bus, state_store, overlay_manager, chart_service, registry, *, dashboard_level: Callable[[], int] = lambda: 1, active_profile: Callable[[], str] = lambda: "", request_display_publish: Callable[[], None] = lambda: None)`.
  - Sygnały: `warningStatusChanged, flagOverlayChanged, inboxChanged, verdictChanged, takeoverAckFlashChanged`.
  - Property: `activeWarnings, isWarningActive, hasAcknowledgedAlarms, hasAlarms, activeFlagOverlay, hasFlagOverlay, takeoverState, takeoverAckFlash, inbox, verdictLevel, verdictText, verdictKey, stopChecklist`.
  - Sloty: `acknowledge_flag(str)`, `inbox_mark_done(str)`, `clear_inbox()`, `acknowledge_warning()`.
  - Metody: `consume_button(button: str) -> bool` (ciało = dzisiejsze `main.py:1416-1443`, z `self._dashboard_level()` zamiast `self._dashboardLevel`; zwraca `True` gdy nacisk został zjedzony), `recall_warning_pending() -> bool` (`self._warningAcknowledged and bool(self._activeWarnings)`), `recall_warning() -> None` (`_warningAcknowledged = False; warningStatusChanged.emit()`), `ack_pending() -> bool`, `snapshot() -> dict` (`{"verdict": self._verdict, "takeover": None | takeoverState}` wg `main.py:1226-1227`), `stop_entered() -> None` (`_stop_entered_ts = time.time(); inboxChanged.emit()`), `post_driver_message(str)`, `check_warnings()`, `cycle_warnings()`, `tick()`.
  - Timery: 42 ms → `tick()` = `overlay_manager.tick()`, `check_warnings()`, `_recompute_verdict()` gdy minęło ≥ 0,5 s, wygaszenie ack flash; 2 s → `cycle_warnings()`.
  - Subskrypcja: `event/inbox_clear`.
- Consumes (Dashboard dostaje keyword-only): `consume_button`, `recall_warning_pending`, `recall_warning`, `alerts_snapshot`, `on_stop_entered`; domyślne: `lambda b: False`, `lambda: False`, `lambda: None`, `lambda: {"verdict": {"level": "calm", "text": CALM, "key": None}, "takeover": None}`, `lambda: None`.

- [ ] **Step 1: Napisać testy**

```python
# tests/viewmodels/test_alerts.py
import pathlib, pytest
from backend.cars.profile import load_profile
from backend.channels.registry import ChannelRegistry
from backend.dash.chart_service import ChartDataService
from backend.dash.overlay_manager import OverlayManager
from backend.data_bus.state_store import StateStore
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.toyota_poll_service import poll_channels
from backend.viewmodels.alerts import AlertsViewModel

REPO = pathlib.Path(__file__).resolve().parents[2]

@pytest.fixture
def alerts(qapp, tmp_repo):
    bus = TelemetryBus()
    car = load_profile("corolla_hev", root=str(REPO), limits_path=str(tmp_repo / "car_limits.json"))
    registry = ChannelRegistry(car, poll_channels())
    overlay = OverlayManager(bus, registry.thresholds())
    published = []
    vm = AlertsViewModel(bus, StateStore(bus), overlay, ChartDataService(bus), registry,
                         request_display_publish=lambda: published.append(1))
    return bus, vm, overlay, published, qapp

def test_ack_pending_with_an_alarm(alerts):
    bus, vm, _, _, _ = alerts
    assert not vm.ack_pending()
    bus.publish("sensor/coolant_temp", 118.0)        # Corolla alarm at 113 °C
    vm.tick()
    assert vm.ack_pending()
    assert vm.consume_button("OK") is True
    assert not vm.ack_pending()

def test_a_plain_button_is_not_consumed(alerts):
    _, vm, _, _, _ = alerts
    assert vm.consume_button("OK") is False and vm.consume_button("Left") is False

def test_expired_overlay_takeover_is_still_dismissed_by_ok(alerts):
    _, vm, _, _, _ = alerts
    vm._inbox.add_incoming("t1", "pit", "Box")       # inbox entry, no overlay (expired)
    assert vm.hasFlagOverlay is False and vm.takeoverState["state"] == "pending"
    assert vm.consume_button("OK") is True
    assert vm.takeoverState["state"] == "acked"

def test_race_clear_from_the_pit_wall_clears_the_inbox(alerts):
    bus, vm, _, _, qapp = alerts
    vm._inbox.add_incoming("t1", "pit", "Box")
    bus.publish("event/inbox_clear", {})
    for _ in range(3): qapp.processEvents()
    assert vm.inbox == []

def test_stop_checklist_lists_pit_messages_before_the_stop(alerts):
    _, vm, _, _, _ = alerts
    vm._inbox.add_incoming("t1", "pit", "Box")
    vm.post_driver_message("Problem")
    assert vm.stopChecklist == []
    vm.stop_entered()
    assert [e["text"] for e in vm.stopChecklist] == ["Box"]

def test_alert_changes_ask_the_dash_to_republish(alerts):
    _, vm, overlay, published, _ = alerts
    overlay.push_flag("pit", "Box now", source="admin")
    vm.tick()
    assert published == [1]
```

- [ ] **Step 2: Uruchomić, oczekiwać ImportError**

Run: `venv/bin/python -m pytest -q tests/viewmodels/test_alerts.py`
Expected: FAIL, `cannot import name 'AlertsViewModel'`

- [ ] **Step 3: Utworzyć `backend/channels/stale.py`** i `backend/viewmodels/alerts.py` z kodem przeniesionym z `Dashboard` (lista w **Files**) i metodami z **Interfaces**. `LEVEL_NORMAL`, `LEVEL_SECTION`, `LEVEL_GAUGE_MENU` i `_TAKEOVER_BLOCKING_LEVELS` (z `main.py:84-96`) idą do nowego `backend/viewmodels/levels.py`; `alerts.py` importuje stamtąd `_TAKEOVER_BLOCKING_LEVELS`, `main.py` (a w Zadaniu 5 `dash.py` i testy) importuje `LEVEL_*` stamtąd. Import `takeover_ok_consumes` idzie do `alerts.py`.

- [ ] **Step 4: Przerobić `Dashboard`**: usunąć przeniesiony kod; `handle_button` zaczyna się od `if self._consume_button(button): return`; gałąź Down na `LEVEL_NORMAL`: `if button == "Down" and self._recall_warning_pending(): self._recall_warning(); return`; `input_action`: `warning_recall = action == "Down" and self._recall_warning_pending()`; `update_data`: zostaje odczyt sensorów, `avail`, stop detector (po `"enter"`: `self._on_stop_entered()` zamiast `_stop_entered_ts`/`inboxChanged`); `_build_display_state`: `snap = self._alerts_snapshot()`, `verdict=snap["verdict"], takeover=snap["takeover"]`. `set_controls` i `_on_limits_changed` zostają.

- [ ] **Step 5: Podpiąć**: w `main()` najpierw `alerts = AlertsViewModel(bus, state_store, overlay_manager, chart_service, registry, dashboard_level=lambda: dashboard.dashboardLevel, active_profile=lambda: dashboard.activeProfileName, request_display_publish=lambda: dashboard._schedule_display_publish())`, potem `dashboard = Dashboard(..., consume_button=alerts.consume_button, recall_warning_pending=alerts.recall_warning_pending, recall_warning=alerts.recall_warning, alerts_snapshot=alerts.snapshot, on_stop_entered=alerts.stop_entered)`; kontekst `"alerts"`; `build_menu(..., alerts=alerts)`; porty i `wiring.py` wg **Files**; `DashView.qml` wg **Files**. Fixtury w `tests/test_dashboard_controls.py` i `tests/test_dashboard_ports.py` (testy dotykające alarmów) budują `alerts` tak samo i przekazują wstrzyknięcia do `Dashboard`; pozostałe trzy pliki mogą zostać przy domyślnych `lambda`; `test_dashboard_ports.py`: `DashboardDashPort(d, alerts)`, `DashboardMessagesPort(alerts)`; `test_ack_pending_with_an_alarm` usunąć stamtąd (przeniesiony); `test_down_still_recalls_an_acknowledged_warning` ustawia `alerts._warningAcknowledged`/`alerts._activeWarnings` i sprawdza `alerts._warningAcknowledged`.

- [ ] **Step 6: Testy**

Run: `venv/bin/python -m pytest -q --ignore=archive`
Expected: `1130 passed` (−1 przeniesiony, +6 nowych). `test_window_loads_the_way_main_loads_it` zielony = `DashView.qml` nie woła nieistniejących property.

- [ ] **Step 7: Commit**

```bash
git add backend/channels/stale.py backend/viewmodels/alerts.py tests/viewmodels/test_alerts.py main.py backend/app frontend/dash/DashView.qml tests
git commit -m "viewmodels: alarms, flags, inbox and verdict leave Dashboard for AlertsViewModel"
```

---

### Task 5: `DashViewModel` i koniec nazwy `dashboard`

**Files:**
- Create: `backend/viewmodels/dash.py` (reszta `Dashboard` + `_KEY_TO_INDEX`, `_N_SENSOR_SLOTS`, `_qml_thresholds`, `_ID_TO_LEGACY_INDEX`, `_N_SECTIONS`, `_N_MODULES`; `LEVEL_*` są już w `backend/viewmodels/levels.py` od Zadania 4)
- Move (git mv): `tests/test_dashboard_controls.py` → `tests/viewmodels/test_dash_controls.py`; `tests/test_dash_legacy_index.py` → `tests/viewmodels/test_dash_legacy_index.py`; `tests/test_slot_restore_qml.py` → `tests/viewmodels/test_dash_slot_restore_qml.py`; `tests/test_dashboard_ports.py` → `tests/app/test_dashboard_ports.py` (+ `tests/app/__init__.py`); `test_settings_list_has_no_sentinel` z `tests/test_review_fixes.py` → `tests/viewmodels/test_dash_controls.py`.
- Modify: `main.py` (klasa znika; `main()` buduje `DashViewModel` i rejestruje kontekst `"dash"`), `tests/test_main_wiring.py`, `backend/app/wiring.py` (`build_menu(*, bus, dash, alerts, ...)`), `backend/app/dashboard_ports.py` (docstringi `main.Dashboard` → `DashViewModel`)
- Modify: `frontend/dash/DashView.qml` (pozostałe `dashboard.` → `dash.`), sześć modułów + `TirePressure.qml` (`dashboard.` → `dash.`), `MenuView.qml`/inne tylko jeśli grep znajdzie `dashboard.`.

**Interfaces:**
- Produces: `DashViewModel(bus, state_store, overlay_manager, driver_manager, chart_service, registry=None, *, consume_button=…, recall_warning_pending=…, recall_warning=…, alerts_snapshot=…, stint_started: Callable[[], bool] = lambda: False, on_stop_entered=…)` z domyślnymi jak w Zadaniu 4. `set_app_engine(engine | None) -> None` zastępuje `dashboard._appEngine = …` (dwa miejsca w `main()`, jedno w teście okna). Reszta API bez zmian.
- `backend/app/wiring.build_menu(*, bus, dash, alerts, driver_manager, registry, controls, state_store, car_id, car_name, channel_sources, root, cfg, recorders, catalog, selection, restarter, media=None, car_pinned=False) -> Menu`.

- [ ] **Step 1: Napisać test z Review Focus 1** w `tests/viewmodels/test_dash_controls.py` (po przeniesieniu pliku, z poprawionym `parents[2]` i fixturą budującą `AlertsViewModel` + `DashViewModel` z wszystkimi wstrzyknięciami):

```python
def test_remote_button_acks_an_alarm_and_reports_done(dash):
    d, alerts, bus, qapp = dash            # fixtura zwraca (DashViewModel, AlertsViewModel, bus, qapp)
    done = []
    bus.subscribe("event/button_done", lambda t, data: done.append(data))
    bus.publish("sensor/coolant_temp", 118.0)
    alerts.tick()
    assert alerts.ack_pending()
    d.handle_remote_button("OK", "c1")
    assert not alerts.ack_pending()
    assert done and done[0]["id"] == "c1" and "seqBefore" in done[0] and "seq" in done[0]
```

- [ ] **Step 2: Uruchomić, oczekiwać ImportError**

Run: `venv/bin/python -m pytest -q tests/viewmodels/test_dash_controls.py`
Expected: FAIL, `No module named 'backend.viewmodels.dash'`

- [ ] **Step 3: Utworzyć `backend/viewmodels/dash.py`**: przenieść resztę `Dashboard` i stałe, zmienić nazwę klasy, dodać `stint_started` do konstruktora (zamiast `_stint_started_provider` wpisywanego z zewnątrz) i `set_app_engine`. `main.py` importuje `DashViewModel`, `LEVEL_*` nie są już potrzebne w `main.py`.

- [ ] **Step 4: Zmienić nazwę w QML i adapterach**: wszystkie `dashboard.` → `dash.` w `frontend/`; kontekst `"dash"`; `wiring.build_menu(dash=…)`; `AppStatus`/porty dostają `dash`; docstringi. Przenieść testy (`git mv`), poprawić importy na `from backend.viewmodels.dash import DashViewModel, _ID_TO_LEGACY_INDEX` i `from backend.viewmodels.levels import LEVEL_NORMAL, LEVEL_SECTION`, `parents[1]` → `parents[2]`, kontekst w harnessie `test_dash_slot_restore_qml.py` → `"dash"`.

- [ ] **Step 5: Testy i grep**

Run: `venv/bin/python -m pytest -q --ignore=archive && grep -rn "dashboard\.\|admin\." frontend; grep -rn "main\.Dashboard\|main\.AdminBackend\|import main$" backend tests`
Expected: `1131 passed`; oba grepy puste (poza `tests/test_main_wiring.py`, który znika w Zadaniu 6).

- [ ] **Step 6: Commit**

```bash
git add -A backend/viewmodels backend/app frontend tests main.py
git commit -m "viewmodels: Dashboard becomes DashViewModel; QML reads dash, alerts, gps, raceInfo"
```

---

### Task 6: Bootstrap i 4-linijkowy `main.py`

**Files:**
- Create: `backend/app/bootstrap.py`
- Move: `tests/test_main_wiring.py` → `tests/app/test_bootstrap.py`
- Modify: `main.py` (zostaje tylko entry point)

**Interfaces:**
- Produces w `backend/app/bootstrap.py`: `ROOT: str` (katalog aplikacji = trzy poziomy nad tym plikiem), `context_properties(*, dash, alerts, gps, race_info, menu, timing) -> dict[str, QObject]` (zwraca `{"dash": …, "alerts": …, "gps": …, "raceInfo": …, "menu": …, "timing": …}`), `run(argv: list[str]) -> int` (dzisiejsze `main()` bez `sys.exit`; zwraca kod z `app.exec()`), `_clear_qt_location_cache()`. Każde `os.path.dirname(os.path.abspath(__file__))` z `main()` (linie 2636, 2649, 2687, 2710) staje się `ROOT`.
- `main.py`:

```python
import sys
from backend.app.bootstrap import run

if __name__ == "__main__":
    sys.exit(run(sys.argv))
```

- [ ] **Step 1: Przenieść `tests/test_main_wiring.py` → `tests/app/test_bootstrap.py`** (`git mv`), `parents[1]` → `parents[2]`, a w `test_window_loads_the_way_main_loads_it` pętla `for name, obj in context_properties(dash=…, alerts=…, gps=…, race_info=…, menu=bridge, timing=timing).items()`. Dodać:

```python
def test_root_is_the_app_directory():
    from backend.app.bootstrap import ROOT
    assert os.path.isfile(os.path.join(ROOT, "main.py")) and os.path.isdir(os.path.join(ROOT, "frontend"))
```

- [ ] **Step 2: Uruchomić, oczekiwać ImportError**

Run: `venv/bin/python -m pytest -q tests/app/test_bootstrap.py`
Expected: FAIL, `No module named 'backend.app.bootstrap'`

- [ ] **Step 3: Utworzyć `backend/app/bootstrap.py`** z treścią `main()` i `_clear_qt_location_cache`; `global _service_cleanup` zostaje zmienną modułu bootstrapu. Skrócić `main.py` do czterech linii.

- [ ] **Step 4: Testy, długość pliku, start aplikacji**

Run: `venv/bin/python -m pytest -q --ignore=archive && wc -l main.py && (QT_QPA_PLATFORM=offscreen venv/bin/python main.py > /private/tmp/claude-501/-Users-szymonprotynski-Desktop-chrono-racer/93602bed-9689-4514-9279-0607a726ac6f/scratchpad/startup-after.log 2>&1 & pid=$!; sleep 12; kill $pid); diff <(grep -v "^\[kafka\]\|ts=" …/startup-before.log) <(grep -v "^\[kafka\]\|ts=" …/startup-after.log)`
Expected: `1132 passed`; `main.py` ≤ 6 linii; log "po" ma tę samą linię `[main] screens=` i żadnych nowych linii `Error`/`TypeError`/`ReferenceError` względem logu "przed".

- [ ] **Step 5: Commit**

```bash
git add backend/app/bootstrap.py main.py tests/app
git commit -m "app: main.py is an entry point; the wiring lives in backend/app/bootstrap.py"
```

---

### Task 7: Sprzątanie odwołań i weryfikacja końcowa

**Files:**
- Modify: docstringi wspominające `main.Dashboard`/`AdminBackend`: `backend/app/ports.py`, `backend/app/dashboard_ports.py`, `backend/controls/commands.py:123,203`, `backend/stint/stopdetect.py`, `backend/dash/ack_flash.py`, `backend/dash/display_state.py`, `backend/menu/bridge.py`, `backend/dash/ui_settings.py:3` (lista z `grep -rn "main\.Dashboard\|AdminBackend\|main\.py" backend frontend --include=*.py --include=*.qml`).
- Modify: `docs/superpowers/specs/2026-10-19-viewmodels-split-design.md` — status na "zrealizowany", tabela zależności uzupełniona o to, co wykonawca dopisał w trakcie.

- [ ] **Step 1: Poprawić docstringi** (tylko tekst; nazwy `DashViewModel`, `AlertsViewModel`, `RaceInfoViewModel`, `backend/viewmodels/…`).

- [ ] **Step 2: Weryfikacja ze spec**

Run:
```bash
venv/bin/python -m pytest -q --ignore=archive
grep -rn "dashboard\.\|admin\." frontend
grep -rn "import main\b\|from main import\|main\.Dashboard\|AdminBackend" backend tests
wc -l main.py backend/viewmodels/*.py
```
Expected: `1132 passed`; dwa grepy puste; `main.py` ≤ 6 linii; żaden plik w `backend/viewmodels/` powyżej ~1300 linii (`dash.py` będzie największy).

- [ ] **Step 3: Commit**

```bash
git add backend docs
git commit -m "docs: the view model split is done; comments point at backend/viewmodels"
```
