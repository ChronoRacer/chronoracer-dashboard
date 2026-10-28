# Poprawki po przeglądzie architektury — plan wykonania

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Usunąć długi wskazane w przeglądzie z 2026-10-27: stan slotów w Pythonie zamiast `findChild`, jeden model danych dla ekranu, odchudzony `DashViewModel`, logowanie z czasem, zegar monotoniczny, narzędzia projektu.

**Architecture:** `DashViewModel` staje się właścicielem stanu slotów (`_slotConfigs` to jedyna prawda: moduł i konfiguracja każdego z trzech slotów). Moduł QML dziedziczy z `ModuleBase.qml`, które daje mu `values` (push z Pythona, bez Timerów), `sectionIndex`, `menuActive`, odbiór konfiguracji (`applyRequested`) i zgłaszanie jej zmian (`currentConfig` → `dash.set_slot_config`). Status sieci i łącza wychodzi do `ConnectivityViewModel`. Maszyna widoków konsoli znika.

**Tech Stack:** Python 3.12, PySide6 6.11, QML (QtQuick 6.8), pytest, ruff.

**Spec:** ocena z 2026-10-27 (artefakt „Ocena architektury aplikacji pokładowej”); lista punktów 01–14. Punkty pominięte: 06 (decyzja o transporcie pit-wall, poza zakresem), 14 (spooling Kafki, nowa funkcja).

## Global Constraints

- Importy zawsze z prefiksem `backend.` (`tests/test_import_layout.py`).
- Nic w `backend/` i `frontend/` nie zapisuje plików; stan w `STATE_DIR`.
- Kontrakt `event/display_state` dla pit-wallu bez zmian kluczy (`view` zostaje stałą `"overview"`).
- Testy uruchamiane jako `./venv/bin/python -m pytest` (po Task 1: z korzenia, bez argumentów).
- Komunikaty logów zachowują prefiks `[tag]` (testy z `capsys` czytają stdout).

## Review Focus

1. Zapis układu po zmianie kanału w menu modułu: `saveCurrentConfig()` musi zapisać dokładnie to, co moduł pokazuje (test w Task 5: `test_slot_config_reported_by_module_is_what_gets_saved`).
2. Wczytanie układu, w którym moduł slotu się nie zmienia, a kanał tak: moduł musi przeładować konfigurację bez przeładowania pliku (Task 5: `test_load_config_with_same_module_reapplies_channel`).
3. Pusty `config` w profilu: moduł zostaje przy domyślnych kanałach i zgłasza je do Pythona, więc zapis nie gubi ich (Task 5: `test_module_defaults_are_reported_for_empty_config`).
4. Skok zegara systemowego po starcie Pi: świeżość odczytów nie może zależeć od `time.time()` (Task 7: `test_staleness_survives_wall_clock_jump`).
5. Zawieszony `iwgetid`: wątek GUI nie czeka (Task 8: sondowanie w wątku roboczym, `test_probe_runs_off_the_gui_thread`).

---

### Task 1: Narzędzia projektu

**Files:**
- Create: `pytest.ini`, `ruff.toml`, `README.md`
- Modify: `backend/app/bootstrap.py:371` (ścieżka QML od `ROOT`), `requirements.txt` (ruff)

- [ ] `pytest.ini`: `[pytest]`, `testpaths = tests`, `filterwarnings = ignore::DeprecationWarning`.
- [ ] `ruff.toml`: `line-length = 120`, `target-version = "py312"`, `[lint] select = ["E", "F", "W"]`, `ignore = ["E501", "E731", "E741"]`, `exclude = ["archive", "venv", ".superpowers", "obd_logs"]`.
- [ ] Zainstalować ruff do venv, dopisać `ruff==<zainstalowana>` do `requirements.txt`; uruchomić `./venv/bin/ruff check .` i naprawić błędy (nieużywane importy, nieużywane zmienne).
- [ ] `bootstrap.py`: `dash_qml = os.path.join(ROOT, "frontend", "DashWindow.qml")`.
- [ ] `README.md` (po polsku, ~40 linii): co to jest, jak uruchomić (`CAR_PROFILE=symulator ./venv/bin/python main.py`), jak testować (`pytest`), gdzie dokumentacja (`docs/architektura-pokladowa.md`), struktura katalogów w pięciu wierszach.
- [ ] Run: `./venv/bin/python -m pytest -q` z korzenia → `1160 passed`.
- [ ] Commit: `tools: pytest.ini, ruff, README; QML path from ROOT`.

### Task 2: Jedne wartości domyślne konfiguracji

**Files:**
- Modify: `config.py` (dodać `CSV_LOG_PERIOD = 5.0`), `backend/app/bootstrap.py` (każde `getattr(config, "X", d)` → `config.X`), `backend/viewmodels/race_info.py:51`.

- [ ] Test `tests/test_config_paths.py::test_every_setting_bootstrap_reads_exists_in_config`: parsuje `bootstrap.py` AST-em, zbiera atrybuty `config.<NAME>` i sprawdza `hasattr(config, NAME)`; asercja, że w `bootstrap.py` i `race_info.py` nie ma wywołania `getattr(config, ...)`.
- [ ] Implementacja. Run tests → PASS. Commit: `config: one place for defaults`.

### Task 3: Logowanie przez `logging`

**Files:**
- Create: `backend/app/logsetup.py` — `setup_logging(level=logging.INFO) -> None`: `StreamHandler(sys.stderr)`, format `"%(asctime)s %(levelname).1s %(message)s"`, `datefmt="%Y-%m-%d %H:%M:%S"`; idempotentne (nie dubluje handlerów).
- Modify: każdy plik `backend/**/*.py` z `print(` → `log = logging.getLogger(__name__)` i `log.info/warning/error`; `backend/app/bootstrap.py` woła `setup_logging()` jako pierwsze.
- Modify: `tests/conftest.py` — autouse fixture `_logs_to_stdout`: dodaje do root loggera `StreamHandler(sys.stdout)` z formatem `"%(message)s"` na czas testu (capsys widzi logi jak dawniej), poziom DEBUG.
- Modify: `start-dashboard.sh` — komentarz, że czas i poziom dopisuje aplikacja.

- [ ] Skrypt w scratchpadzie: regex `print\((f?"\[...)` → `log.info(`; `print("...", x)` (10 miejsc) ręcznie → `log.info("... %s", x)`; linie z `file=sys.stderr` → `log.error`. Dla `[kafka] not started`, `[shutdown]`, `failed`, `error` → `log.warning`/`log.error`.
- [ ] Test `tests/test_logsetup.py`: `setup_logging()` dwa razy → jeden handler; rekord ma datę w formacie `YYYY-MM-DD HH:MM:SS`.
- [ ] Run: `grep -rn "print(" backend` → tylko `tools/` i `main.py` mogą mieć `print`. Full tests PASS. Commit: `logging: timestamps and levels instead of print`.

### Task 4: Zegar monotoniczny dla świeżości odczytów

**Files:**
- Modify: `backend/data_bus/state_store.py` (`time.monotonic()` w `_on_sensor`; `clock` wstrzykiwalny w konstruktorze), `backend/viewmodels/dash.py`, `backend/viewmodels/alerts.py:320`, `backend/app/status.py` (domyślny `clock=time.monotonic`), `backend/app/wiring.py`.
- Test: `tests/test_state_store.py` (nowy).

- [ ] `test_staleness_survives_wall_clock_jump`: `StateStore(bus, clock=fake)`; publish; `fake` idzie o 5 s; `get_sensor_timestamps()["rpm"]` to czas z `fake`, nie `time.time()`.
- [ ] Wszyscy czytelnicy stempli używają `time.monotonic()`; `AppStatus` domyślnie `time.monotonic` (testy podają własny `clock`).
- [ ] Full tests PASS. Commit: `state: monotonic clock for reading freshness`.

### Task 5: Stan slotów w Pythonie, `ModuleBase.qml`, jeden model danych

**Files:**
- Create: `frontend/dash/modules/ModuleBase.qml`
- Create: `frontend/dash/GaugeSlot.qml` (jeden slot: dwa loadery + animacja; `property int index`, `function show(file, fromTop)`)
- Modify: `backend/viewmodels/dash.py`, `frontend/dash/DashView.qml`, sześć modułów w `frontend/dash/modules/`, `frontend/dash/modules/MapSlot.qml`, `RaceInfo.qml` (tylko dziedziczenie)
- Modify: `backend/app/bootstrap.py`, `tools/walk_menu.py`, `tools/render_menu.py` (bez `set_app_engine`)
- Delete: `tests/viewmodels/test_dash_legacy_index.py`
- Test: `tests/viewmodels/test_dash_slots.py` (nowy, bez QML), `tests/viewmodels/test_dash_slot_restore_qml.py` (rozszerzyć)

**Interfaces (Python, `DashViewModel`):**
- `@Property("QVariantMap", notify=valuesChanged) values` — świeże odczyty po kluczu; `valuesChanged` co tick `update_data`.
- `@Property("QVariantList", notify=slotConfigsChanged) slotConfigs` — `[{"module": id, "config": {...}}] * 3`; jedyna prawda.
- `@Property("QVariantList", notify=selectionChanged) sectionModuleIds` — `[s["module"] for s in _slotConfigs]`.
- `@Slot(int, "QVariant") set_slot_config(index, config)` — moduł zgłasza pełny słownik swojej konfiguracji; zmiana → `_schedule_display_publish()`; bez emisji `slotConfigsChanged`.
- `saveCurrentConfig()` zapisuje `_slotConfigs`; `loadConfig(i)` ustawia `_slotConfigs` z `DriverManager`, emituje `slotConfigsChanged` i `selectionChanged`.
- `@Slot(int, result=str) keyForIndex(i)` zostaje (stare zapisy SixData), oparty o stałą `_LEGACY_INDEX_KEYS`.
- Usunięte: `sensorValues`, `sectionSensorSelection`, `getSensorValues`, `getSensorAvailable`, `sensorValuesByKey`, `sensorList`, `_KEY_TO_INDEX`, `_ID_TO_LEGACY_INDEX`, `_apply_profile`, `_capture_current_slots`, `_restore_sensor_keys`, `set_app_engine`, `_appEngine`, `_sectionSensorSelection`.

**Interfaces (QML, `ModuleBase`):**
- `property int sectionIndex: -1`, `property bool menuActive`, `property var values` (binding do `dash.values`), `property var currentConfig: ({})` (moduł nadpisuje bindingiem), `signal applyRequested(var cfg)`, `function pushConfig()`, `function liveText(prof)`, `function fmt(prof, v)`.
- Na `sectionIndexChanged`, `dash.slotConfigsChanged`: `_apply()` → `applyRequested(cfg)` z `_applying = true`, potem `pushConfig()`.
- `onCurrentConfigChanged: if (!_applying && sectionIndex >= 0) pushConfig()`.

- [ ] Testy bez QML (`test_dash_slots.py`): `set_slot_config` zmienia `slotConfigs[i].config`; `saveCurrentConfig` zapisuje to do `DriverManager`; `loadConfig` emituje oba sygnały; Up/Down w `LEVEL_SECTION` zmienia `slotConfigs[sel].module`; `values` zawiera tylko świeże klucze.
- [ ] Testy QML (`test_dash_slot_restore_qml.py`): istniejące przypadki + `test_slot_config_reported_by_module_is_what_gets_saved` (ustawić `selectedProfileIndex` w module slotu 1 → `d.slotConfigs[1]["config"]["sensorKey"]` równe), `test_load_config_with_same_module_reapplies_channel`, `test_module_defaults_are_reported_for_empty_config`, `test_modules_have_no_timers` (żaden `QQuickTimer` wśród dzieci modułu).
- [ ] `ModuleBase.qml`, potem moduły jeden po drugim: SingleGauge, SingleGaugeV2, TwoSlot, FourGauges, SixData, TirePressure (klucze `tire_pressure_*` zamiast indeksów 7–10), MapSlot, RaceInfo.
- [ ] `GaugeSlot.qml` + `DashView.qml` z `Repeater { model: 3 }`; `onSelectionChanged` czyta `dash.sectionModuleIds` i `dash.moduleRegistry` (plik po id), kierunek animacji z `dash.cycleOrder`.
- [ ] `tests/app/test_bootstrap.py::test_window_loads_the_way_main_loads_it`: zamiast `loaderLeft` szuka `GaugeSlot` o `index == 0` (objectName `slot0`).
- [ ] Full tests PASS; `tools/walk_menu.py OUT` renderuje bez ostrzeżeń QML. Commit: `dash: slot state lives in Python; modules inherit ModuleBase; no index arrays`.

### Task 6: Status sieci i łącza poza `DashViewModel`

**Files:**
- Create: `backend/viewmodels/connectivity.py` — `ConnectivityViewModel(QObject)`: `networkName: str`, `signalStrength: int`, `serverConnected: bool`; `probe=wifi_probe` wstrzykiwalny, sondowanie w `threading.Thread(daemon=True)` co 5 s, wynik przez sygnał `_probed(str, int)` (QueuedConnection); `set_kafka_service(svc)`, `refresh_link()` co 2 s z `QTimer`.
- Create: `backend/app/wifi.py` — `wifi_probe() -> tuple[str, int]` (dawna treść `update_network_status`).
- Modify: `backend/viewmodels/dash.py` (usunąć sieć, link, `linkTimer`, `networkTimer`), `backend/app/bootstrap.py` (`context_properties(..., connectivity=...)`), `frontend/dash/DashView.qml` (`connectivity.signalStrength`, `connectivity.serverConnected`), `tools/walk_menu.py`, `tools/render_menu.py`, `tests/app/test_dashboard_ports.py::test_server_dot_follows_the_kafka_producer` → `tests/viewmodels/test_connectivity.py`.

- [ ] `test_probe_runs_off_the_gui_thread`: `probe` zapisuje `threading.current_thread()`; po `processEvents` różny od głównego, a `networkName` ustawione.
- [ ] `test_server_dot_follows_the_kafka_producer` przeniesiony.
- [ ] Commit: `connectivity: Wi-Fi probe off the GUI thread, link state out of the dash`.

### Task 7: Maszyna widoków konsoli znika

**Files:**
- Modify: `backend/viewmodels/dash.py` (usunąć `currentView`, `set_view`, `_on_set_view`, `pitStopSecs`, `_stop_detector`, `_stint_started`, `_on_stop_entered`, `viewChanged`, gałęzie `"stop"` w `handle_button`), `backend/viewmodels/alerts.py` (`stop_entered`, `stopChecklist`, `_stop_entered_ts`), `backend/controls/controls.py` (bez kontrolki `view`), `backend/controls/commands.py` (bez `VIEWS`, `next_view`, gałęzi `view` w `route_extra_command`), `config/controls_policy.json`, `backend/app/bootstrap.py`, `backend/dash/display_state.py` (`view` zawsze `"overview"`), `tools/make_menu_scenarios.py` jeśli używa.
- Delete: `backend/stint/stopdetect.py`, `tests/test_stop_autoenter.py`.
- Modify tests: `tests/test_controls.py` (przypadki `view` → `night`), `tests/test_command_routing.py`, `tests/viewmodels/test_dash_controls.py::test_left_right_and_the_view_control_do_nothing_without_the_console` → `test_left_right_do_nothing_on_the_plain_dash`.

- [ ] Commit: `dash: drop the console view machine and the stop auto-enter`.

### Task 8: `commands.py` rozbity według odbiorców

**Files:**
- Rename: `backend/controls/commands.py` → `backend/dash/module_menu.py` (reguły menu modułu: `MENU_LEVEL_*`, `menu_action`, `gauge_menu_should_close`, `menu_payload`, `module_menu_available`, `menu_first_level`).
- Move: `takeover_ok_consumes` → `backend/viewmodels/levels.py`; `route_extra_command`, `_to_float`, `_to_bool` → `backend/controls/controls.py`.
- Modify: importy w `dash.py`, `alerts.py`, `controls.py`, `tests/test_navigation.py`, `tests/test_command_routing.py`, `tests/test_import_layout.py` (`LEGACY_TOP` bez zmian).

- [ ] Full tests PASS. Commit: `controls: commands.py split by its readers`.

### Task 9: Archiwum poza drzewem

**Files:**
- Delete: `archive/` (git rm).
- Modify: `docs/architektura-pokladowa.md` — akapit o konsoli wskazuje commit `f5b3be8` (`git show f5b3be8:archive/console/README.md`).

- [ ] Commit: `archive: the console UI lives in git history (f5b3be8)`.

### Task 10: Dokumentacja

- [ ] `docs/architektura-pokladowa.md`: sekcja „Ekran: QML” opisuje `ModuleBase`, `GaugeSlot`, push `dash.values`; sekcja o plikach wymienia `connectivity`; usunąć wzmianki o `set_view`/Zjazd.
- [ ] Commit: `docs: architecture after the review fixes`.
