# Menu główne, tryby, tory, sesje — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Po starcie aplikacji menu główne (Jazda, Wyścig, Tory, Samochód, Sesje, Ustawienia); tryby tylko przełączają układy; tory jako bramki a→b z linią środka (nagrywanie przejazdem, import z pendrive’a); pomiar okrążeń do 5 sektorów; sesje jawne od wejścia do wyjścia z trybu; wszystko z klawiatury, także nazwy.

**Architecture:** Ekrany w Pythonie (`backend/shell/` szkielet bez Qt + `backend/screens/` ekrany aplikacji) z widokiem jako słownik, który rysuje QML (`car/shell/`). Domeny `backend/tracks/`, `backend/timing/`, `backend/sessions/`, `backend/modes/` zależą od kontraktów (Protocol), nie od SQLite/pendrive’a/Qt. Istniejący `Dashboard` (zegary) jest dostępny dla ekranów tylko przez porty (`backend/app/ports.py`).

**Tech Stack:** Python 3.11, PySide6 6.8 (QML, offscreen do testów i renderów), SQLite, pytest.

**Spec:** `docs/superpowers/specs/2026-10-07-menu-glowne-design.md` (kontrakty, pola widoków, klawisze) · wymagania kierowcy: `docs/koncepcja-menu-glownego.md`

## Global Constraints

- Praca wyłącznie w `~/dashboard_app_menu` (gałąź `feature/menu-glowne`) albo we własnym worktree zadania (`~/dashboard_app_menu_<x>`, gałąź `feature/menu-<x>`); **nigdy** w `~/dashboard_app_corolla` (działa w aucie) ani `~/dashboard_app`.
- Nie uruchamiać `main.py` w żadnym katalogu z danymi auta; smoke-testy tylko w kopii w scratchpadzie z `CAR_PROFILE=sim RACEBOX_ENABLED=0 INPUTS= QT_QPA_PLATFORM=offscreen`.
- Bez `pkill -f`, bez `sudo`, bez dostępu do `/dev/ttyUSB*`, `/dev/input`, Bluetooth.
- Testy: `./venv/bin/python -m pytest -q` (z katalogu worktree; `tests/conftest.py` ustawia `QT_QPA_PLATFORM=offscreen`).
- `backend/` nie importuje `config`; importy zawsze `backend.<pakiet>…` (pilnuje `tests/test_import_layout.py`; nowe pakiety dopisać do `PACKAGES`).
- Kontrakty z wieloma możliwymi implementacjami = `typing.Protocol` (albo ABC, gdy jest wspólny kod); klasy wysokiego poziomu dostają zależności w konstruktorze.
- Pliki `backend/shell/*` poza `bridge.py` i wszystkie `backend/screens/*`, `backend/tracks/*`, `backend/timing/*` (poza `bus_sink.py` używającym szyny), `backend/sessions/*`, `backend/modes/*` — **bez importu PySide6**.
- Teksty dla kierowcy po polsku, bez WIELKICH LITER; komentarze i nazwy w kodzie po angielsku, w stylu repo (docstring mówi „po co”).
- Maks. 5 sektorów (4 bramki sektorów); tylko pętle (start = meta).
- W trybie (Jazda/Wyścig) jedyne skutki klawiszy: zmiana układu, potwierdzenie alarmu, pytanie o zakończenie.
- Commit po każdym zadaniu; wiadomości po angielsku w stylu repo (`area: what`), stopka `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- Przerwa w GPS (0,5 s) dokładnie na bramce start/meta — okrążenie ma się zaliczyć z interpolowanym czasem; przerwa > 1 s — bez fałszywego przecięcia; cofanie przez bramkę — bez okrążenia. Testy: Task 7.
- Pendrive z uszkodzonymi/obcymi/za dużymi plikami, katalog `TRACKS` wielkimi literami, brak katalogu — lista bez wyjątku, z liczbą pominiętych plików. Testy: Task 3.
- Litery i cyfry wciśnięte w trybie jazdy — litery nic, cyfry 1–8 zmieniają układ; w menu cyfry nic nie robią; w polu tekstowym wszystko się wpisuje. Testy: Task 5, Task 10.
- Stara baza torów (wiersze z zerami, jeden sektor ustawiony) i stary `drives.db` (bez nowych kolumn, z otwartą jazdą) — migracja w miejscu, nic nie ginie. Testy: Task 2, Task 9.
- Zamknięcie aplikacji (SIGTERM) w trakcie trybu — sesja zamknięta z czasem końca, nic nie wisi. Testy: Task 10, Task 11, Task 18.

## Kolejność i podział (maks. 2 agentów naraz + koordynator)

| faza | koordynator | agent 1 | agent 2 |
|---|---|---|---|
| 0 | Task 0 (kontrakty) | — | — |
| 1 | Task 10 (szkielet UI), Task 11 (tryby), Task 12 (auta) | A: Task 1–5 (tory + klawiatura) | B: Task 6–9 (GPS, pomiar, sesje) |
| 2 | Task 14 (porty Dashboard), Task 18 (main) | C: Task 13 (QML) | D: Task 15–17 (ekrany) |
| 3 | Task 19 (rendery, smoke), Task 20 (dokumentacja), przegląd | przegląd zgodności ze spec | przegląd jakości (SOLID) |

Każdy agent pracuje we własnym worktree odgałęzionym od aktualnego `feature/menu-glowne`; koordynator scala gałęzie (pliki zadań są rozłączne).

---

### Task 0: Kontrakty wspólne (koordynator)

**Files:**
- Create: `backend/tracks/__init__.py`, `backend/tracks/model.py`, `backend/tracks/geo.py`
- Create: `backend/timing/__init__.py`, `backend/timing/sample.py` (tylko `GpsSample`), `backend/timing/base.py` (`LapResult`, `TimingSink`, `LapTimer`, `TimingSinks`)
- Create: `backend/sessions/__init__.py`, `backend/sessions/model.py`, `backend/sessions/recorder.py`
- Create: `backend/app/__init__.py`, `backend/app/ports.py` (Protocol-e portów ze spec §6.6)
- Modify: `tests/test_import_layout.py` (`PACKAGES` += tracks, timing, sessions, app)
- Test: `tests/test_tracks_model.py`, `tests/test_tracks_geo.py`, `tests/test_timing_base.py`

**Produces:** dokładnie sygnatury ze spec §1.1, §1.2, §2.1 (`GpsSample`), §2.2, §3 (dataclassy + `SessionRecorder`), §6.6 (porty).

- [ ] Testy geometrii: `distance_m` (1° szerokości ≈ 111 195 m ±50), `LocalProjection` w obie strony (< 1 cm na 2 km), `segment_intersection` (krzyż, równoległe → None, styk w końcu → t=1), `simplify` (prosta 100 punktów → 2 indeksy; kwadrat zachowuje 4 narożniki + zamknięcie), `gate_across` (jazda na północ: `a` na zachodzie), `project` i `point_at` na łamanej L.
- [ ] Testy modelu: `slugify("Tor Poznań") == "tor-poznan"`, `slugify("  ") == "tor"`, `validate()` odrzuca pustą nazwę, 5 bramek sektorów, bramkę 1 m i 500 m, `sector_count()`.
- [ ] `TimingSinks`: wywołuje wszystkie, wyjątek jednego nie zatrzymuje drugiego.
- [ ] Implementacja, `pytest -q` zielone, commit `tracks/timing/sessions: shared contracts for the main-menu work`.

### Task 1: Format pliku toru (agent A)

**Files:** Create `backend/tracks/format.py` · Test `tests/test_track_format.py`

**Interfaces:** Consumes `Track`, `Gate`, `TrackError`, `slugify`, `geo.*` (Task 0). Produces `TrackFormat`, `TrackFormatError`, `ElectraTrackJson`, `FORMATS` (spec §1.3).

- [ ] Testy: przykład z koncepcji dekoduje się (nazwa, 2 sektory, `source="imported"` nadpisywane dopiero w źródle — dekoder zachowuje `source` z pliku, domyślnie "imported"); `encode(decode(x))` == x (po zaokrągleniu 7 miejsc); brak `name` → `TrackFormatError("…nazwa…")`; `format` obcy → błąd; `version: 2` → błąd z „nowsza wersja”; 5 sektorów → błąd; > 5 MB → błąd; nie-JSON/UTF-16/BOM → błąd albo poprawny odczyt BOM (UTF-8-SIG wolno); `lengthM` z pliku zastąpione długością linii środka; `can_decode` true tylko dla `"format": "electra-track"`.
- [ ] Implementacja (`json.loads(data.decode("utf-8-sig"))`, walidacja typów współrzędnych, `Track.validate()`).
- [ ] Commit `tracks: electra-track v1 file format (decode/encode, validation)`.

### Task 2: Repozytorium torów + migracja starej bazy (agent A)

**Files:** Create `backend/tracks/repository.py` · Test `tests/test_track_repository.py`

**Interfaces:** Consumes Task 0, Task 1 (`ElectraTrackJson` do kolumny `data`). Produces `TrackRepository`, `SqliteTrackRepository(path)` (spec §1.4).

- [ ] Testy (`tmp_path`): save/get/list (sortowanie „Łódź” po „Lublin”, przed „Modlin”), zapis dwóch torów o tej samej nazwie → „X 2”, `rename` na zajętą nazwę → `TrackError`, `rename`/`delete` nieistniejącego, `unique_id`, zapis tego samego id zastępuje tor.
- [ ] Testy migracji: baza z tabelą `track_profiles` (schemat ze starego `backend/race/track_profile_service.py` — skopiować DDL do testu) z wierszami: (a) start+S1+S2, (b) start + tylko S2, (c) start = 0/0 (pomijany); po otwarciu repozytorium: 2 tory `source="migrated"`, sektory w kolejności, bramka startu prostopadła do `heading` (heading 90° → bramka biegnie N–S, `a` na północy), długość = `start_width`; drugie otwarcie nie duplikuje (znacznik `meta`); stara tabela nietknięta.
- [ ] Implementacja; commit `tracks: SQLite repository with one-time migration of the old track_profiles`.

### Task 3: Źródła torów — pendrive (agent A)

**Files:** Create `backend/tracks/sources.py` · Test `tests/test_track_sources.py`

**Interfaces:** Produces `TrackSource`, `MediaMounts`, `RemovableMedia(bases=None)`, `UsbTrackSource(mounts, formats=FORMATS, folder="tracks", max_files=200)` (spec §1.5).

- [ ] Testy z `FakeMounts(roots=[tmp/a, tmp/b])`: brak nośników → `[]` + status „Brak pendrive’a”; nośnik bez katalogu → „…nie ma katalogu tracks/”; katalog `TRACKS` (wielkie litery) działa; 2 dobre + 1 uszkodzony + 1 `.txt` → 2 tory, status „Pominięto 1 plik…”; plik 6 MB pominięty; `load(id)` → `source == "imported"`; `load` nieistniejącego → `TrackError`. `RemovableMedia` z `bases=[tmp]` i podmienionym `ismount` (wstrzykiwana funkcja) zwraca tylko punkty montowania.
- [ ] Implementacja; commit `tracks: TrackSource contract and USB pendrive source`.

### Task 4: Nagrywanie toru i budowa toru ze śladu (agent A)

**Files:** Create `backend/tracks/recorder.py` · Test `tests/test_track_recorder.py`

**Interfaces:** Consumes `GpsSample` (Task 0), geo. Produces `RecordedTrace`, `TrackRecorder`, `trace_xy(trace)`, `loop_xy(trace, start_s)`, `build_track(...)`, `MIN_TRACE_M` (spec §1.6) — `trace_xy`/`loop_xy` używa edytor bramek (Task 16).

- [ ] Testy: syntetyczny owal (2 proste 300 m + 2 łuki r=60 m, próbki co 1 m z t co 0,04 s); recorder ignoruje próbki bez fixa i kroki < 0,5 m; `stop()` zwraca ślad; `build_track` z `start_s=10`: bramka start/meta prostopadła do jazdy, długość 30 m; `length_m` ≈ obwód owalu ±2 %; linia środka ≤ 1500 pkt i zamknięta (pierwszy ≈ ostatni ±2 m); sektory w podanych odległościach (±1 m); ślad 150 m → `TrackError`; sektory nierosnące / za blisko → `TrackError`; ślad z 1,3 okrążenia → pętla kończy się na drugim przecięciu start/mety (długość ≈ jeden obwód).
- [ ] Implementacja; commit `tracks: record a lap and build a track from the recorded trace`.

### Task 5: Akcje tekstowe i klawiatura z literami (agent A)

**Files:** Modify `backend/inputs/base.py`, `backend/inputs/keyboard.py` · Test `tests/test_keyboard_input.py` (rozszerzyć), `tests/test_inputs.py` (rozszerzyć)

**Interfaces:** Produces `TEXT_PREFIX = "text:"`, `is_action()` z akcjami tekstowymi, `map_event(ev_type, code, value, mods) -> str | None`, `Modifiers` (shift, altgr, caps), `KeyboardInput` czytający wszystkie klawiatury (`find_keyboards` wstrzykiwalne).

- [ ] Testy: `is_action("text:a")`, `("text:ą")`, `("text:space")`, `("text:backspace")` → True; `("text:")`, `("text:ab")`, `("text: ")` → False. `map_event`: KEY_A → `text:a`, z Shift → `text:A`, CapsLock + Shift → `text:a`, AltGr+A → `text:ą`, AltGr+Shift+Z → `text:Ż`, AltGr+X → `text:ź`, KEY_1 → `text:1`, Shift+KEY_9 → `text:(`, Backspace → `text:backspace`, spacja → `text:space`, KP5 → OK, KP0 → Cancel, KP7 → `config:-1`, strzałki jak dotąd, puszczenie klawisza (value 0) i autorepeat (2) → None, Shift sam → None (ale zmienia stan). Dwie klawiatury: `KeyboardInput` z `find_keyboards=lambda: [d1, d2]` i czytnikiem wstrzykniętym w test → obie przekazują akcje.
- [ ] Implementacja (stan modyfikatorów osobno na urządzenie; docstring keymapy zaktualizowany); commit `inputs: text actions and a full keyboard (letters, Polish AltGr, several keyboards at once)`.

### Task 6: Próbki GPS z RaceBoxa i rozsyłanie (agent B)

**Files:** Modify `backend/data_sources/racebox_service.py` (`bus_updates` + docstring) · Create `backend/timing/feed.py` · Test `tests/test_racebox.py` (rozszerzyć), `tests/test_gps_feed.py`

**Interfaces:** Consumes `GpsSample` (Task 0). Produces `GpsSampleAdapter(clock=time.monotonic)`, `GpsFeed(bus, adapter=None)` z `start/stop/add_listener/remove_listener/last` (spec §2.1).

- [ ] Testy: `bus_updates` zawiera `event/gps_sample` z fixem i bez (fix False, sats); adapter: iTOW 1000 → t=1.0; spadek iTOW z 604 799 960 do 0 → t rośnie o 0,04; brak `itow_ms` → `clock()`; niepoprawny słownik → None. `GpsFeed`: publikacja na `TelemetryBus` → słuchacz dostaje `GpsSample`; usunięty słuchacz nie dostaje; wyjątek słuchacza nie blokuje innych; `last` ustawione.
- [ ] Implementacja; commit `gps: per-frame event/gps_sample from the RaceBox and a GPS sample feed`.

### Task 7: GateLapTimer, postęp i delta, zdarzenia na szynę (agent B)

**Files:** Create `backend/timing/gate_timer.py`, `backend/timing/delta.py`, `backend/timing/bus_sink.py` · Test `tests/test_gate_timer.py`, `tests/test_lap_progress.py`, `tests/test_timing_bus_sink.py`

**Interfaces:** Consumes Task 0 (`Track`, `Gate`, geo, `LapTimer`, `TimingSink`, `LapResult`, `GpsSample`). Produces `GateLapTimer(min_lap_s=10.0, gate_cooldown_s=15.0, max_gap_s=1.0, clock=time.monotonic)`, `LapProgress(track)`, `BusTimingSink(bus)` (spec §2.3–2.5).

- [ ] Testy na torze-prostokącie 400×200 m (bramka start/meta na dolnej prostej, 2 bramki sektorów), próbki co 0,04 s przy 20 m/s, `RecordingSink`:
  - 3 okrążenia → `lap_started(1)`, 2× `lap_completed` z czasem = obwód/20 m/s (±0,01 s), `sectors` sumują się do czasu okrążenia, `valid=True`, `best_lap_time` = minimum;
  - interpolacja: próbki rzadkie (co 0,5 s) → czas przecięcia dokładny ±0,005 s;
  - przerwa w fixie 0,5 s obejmująca bramkę → okrążenie zaliczone (odcinek przez dziurę ≤ `max_gap_s`); przerwa 2 s → brak przecięcia;
  - jazda pod prąd przez bramkę → nic;
  - zawrócenie i ponowny przejazd w < `min_lap_s` → ignorowany;
  - pominięta bramka sektora 1 → `sectors == (None, None, x)`, `valid=False`, czas okrążenia poprawny;
  - `disarm()` → kolejne próbki nic nie robią; `arm()` na nowo czyści stan i woła `sink.reset(track)`;
  - tor bez linii środka → `progress(..., delta_s=None)`;
  - `progress` najwyżej 10×/s.
- [ ] `LapProgress`: na torze z linią środka odległość rośnie monotonicznie wzdłuż okrążenia; po najlepszym okrążeniu delta drugiego, wolniejszego o 1 s równomiernie, kończy się ≈ +1,0 s.
- [ ] `BusTimingSink`: publikuje dokładnie tematy i klucze ze spec §2.5 (w tym `s1..s3`).
- [ ] Implementacja (blokada wokół stanu; `arm/disarm` z innego wątku niż `on_sample`); commit `timing: gate lap timer (a→b gates, up to 5 sectors, interpolated crossings), lap progress and delta, bus events`.

### Task 8: Sesje — menedżer i odczyt (agent B)

**Files:** Create `backend/sessions/manager.py`, `backend/sessions/repository.py` · Test `tests/test_session_manager.py`, `tests/test_session_repository.py`

**Interfaces:** Consumes Task 0 (`SessionInfo`, `SessionSummary`, `LapRecord`, `SessionRecorder`). Produces `SessionManager(recorders, clock=time.time)`, `SessionRepository`, `SqliteSessionRepository(path)` (spec §3).

- [ ] Testy: `begin` woła `begin` wszystkich; drugi `begin` bez `end` najpierw kończy poprzednią; wyjątek w jednym recorderze nie blokuje pozostałych (log); `end` bez sesji → None. Repozytorium na bazie stworzonej przez `DriveStore` z Task 9 **albo** ręcznym DDL: lista od najnowszych, `lap_count`/`best_lap` z tabeli `laps`, stary schemat bez kolumn → `kind="drive"`, brak pliku → `[]`, `laps(id)` po kolei z sektorami z JSON.
- [ ] Implementacja; commit `sessions: session manager and read-only session repository`.

### Task 9: DriveStore i RawSampleRecorder jako zapis sesji (agent B)

**Files:** Modify `backend/recording/drive_store.py`, `backend/recording/raw_sample_recorder.py` · Test `tests/test_drive_store.py` (rozszerzyć), `tests/test_test_drive_setup.py` (dostosować), `tests/test_raw_sample_recorder.py` (nowy)

**Interfaces:** Produces `DriveStore(..., trigger_topic: str | None = "event/obd_status")` + `begin(info: SessionInfo)` / `end()`; `RawSampleRecorder(bus, directory)` + `begin/end` (spec §3).

- [ ] Testy DriveStore (z ręcznym `flush`): `trigger_topic=None` → zdarzenie OBD nie otwiera jazdy; `begin(race, tor)` otwiera wiersz z `kind`, `track_id`, `track_name`; próbki zapisane; `event/lap_completed` → wiersz w `laps` (sektory jako JSON); `end()` ustawia `ended_at`; `begin` przy otwartej → poprzednia zamknięta; stary plik bazy (stary DDL, otwarta jazda) → kolumny dodane, jazda domknięta, nic nie zginęło; dotychczasowe testy automatycznych jazd nadal zielone.
- [ ] Testy RawSampleRecorder: poza sesją nic nie pisze; `begin(drive)` tworzy `sesja_*_drive.csv` z nagłówkiem, próbki trafiają, `end` zamyka; druga sesja = nowy plik.
- [ ] Implementacja; commit `recording: explicit sessions (kind, track, laps) in DriveStore and per-session raw CSV`.

### Task 10: Szkielet UI (koordynator)

**Files:** Create `backend/shell/__init__.py`, `screen.py`, `navigator.py`, `router.py`, `widgets.py`, `fmt.py`, `bridge.py` · Test `tests/test_shell_navigator.py`, `tests/test_shell_router.py`, `tests/test_shell_widgets.py`, `tests/test_shell_fmt.py`, `tests/test_shell_bridge.py`

**Interfaces:** Produces wszystko ze spec §5 (sygnatury dosłownie).

- [ ] Testy: push/pop/replace/remove/pop_to_root i wywołania `on_enter/on_resume/on_leave`; `snapshot()` (base vs overlay, crumbs, toast znika po 2,5 s wg wstrzykniętego zegara); słuchacz wołany tylko przy zmianie; `close()` woła `on_leave` od góry; `route()` wg tabeli spec §5.2; `MenuScreen` (zawijanie, pomija `enabled=False` przy OK); `TextEntryScreen` (litery, polskie znaki, backspace, wybierak, `max_length`, pusty → błąd, `apply` zwraca błąd → zostaje, sukces → zdjęty i `after` wołane); `ConfirmDialog` (domyślnie Nie, ESC = Nie, OK na Tak woła `on_yes` po zdjęciu); `ValueEditScreen` (krok, min/max, „brak”); `fmt` (czasy, dystanse, daty); `ShellBridge` (offscreen `QGuiApplication`): `state` po akcji, sygnał `stateChanged`, tick 4 Hz.
- [ ] Implementacja; commit `shell: Python screen stack, input routing, generic screens and the Qt bridge`.

### Task 11: Tryby (koordynator)

**Files:** Create `backend/modes/__init__.py`, `base.py`, `drive.py`, `race.py` · Test `tests/test_modes.py`

**Interfaces:** Consumes Task 0 + `SessionManager` (Task 8) przez kontrakt (w testach atrapa). Produces `Mode`, `DriveMode`, `RaceMode` (spec §4).

- [ ] Testy z atrapami: `DriveMode.begin` → sesja „drive” z autem; `end` dwa razy → jedna sesja zamknięta; `RaceMode.begin` → sesja „race” z torem, `timer.arm(track, sink)`, słuchacz w feedzie; `end` → `remove_listener`, `disarm`, koniec sesji; `summary()` po 2 okrążeniach („2 okr. · najlepsze 1:42.31”).
- [ ] Implementacja; commit `modes: drive and race modes (session lifecycle, lap timer arming)`.

### Task 12: Katalog aut, zapamiętany wybór, restart (koordynator)

**Files:** Create `backend/cars/catalog.py`, `backend/cars/selection.py`, `backend/app/restart.py`, `cars/sim.json` · Modify `.gitignore` (`car_selection.json`) · Test `tests/test_car_catalog.py`, `tests/test_car_selection.py`, `tests/test_restart.py`

- [ ] Testy: katalog z `tmp/cars/*.json` (zły JSON pominięty, `hidden` ukryte domyślnie); `resolve_car` (env > zapis > domyślne; nieistniejące id pomijane); `JsonCarSelection` zapis atomowy, uszkodzony plik → None; `ExecRestarter` z podmienionym `execv` — woła `cleanup` przed `execv`, argumenty zawierają `-u` gdy `sys.flags.unbuffered`.
- [ ] Implementacja; commit `cars: car catalog, remembered car choice, restart to apply it; hidden sim car for desk runs`.

### Task 13: QML — strony menu, mapa toru, pasek wyścigu (agent C)

**Files:** Create `car/shell/qmldir`, `car/shell/ShellView.qml`, `car/shell/Header.qml`, `car/shell/HintBar.qml`, `car/shell/Toast.qml`, `car/shell/TrackMap.qml`, `car/shell/RaceStrip.qml`, `car/shell/pages/{HomePage,MenuPage,ListPage,TextPage,ValuePage,TrackPage,RecordPage,GateEditorPage,LayoutEditorBar}.qml`, `car/shell/dialogs/{ConfirmDialog,MessageDialog}.qml` · Modify `car/DashWindow.qml` · Create `tools/render_shell.py` (render stron z przykładowych stanów JSON), `docs/design/shell-scenarios/*.json` · Test `tests/test_shell_qml.py`

**Interfaces:** Consumes kontekst `shell` (`state`, `input(action)`) i `timing` (spec §9), `dashboard` (jak dziś). Pola widoków dokładnie wg spec §5.5.

- [ ] Test: dla każdego `kind` z przykładowym stanem (scenariusz JSON) `ShellView` ładuje się bez błędów QML (zbierać `engine.warnings`, oczekiwać pustej listy), `RaceStrip` z atrapą `timing`.
- [ ] Rendery 1280×400 każdej strony (`tools/render_shell.py STATE.json OUT.png`), obejrzane (Read) — bez przycięć, nachodzenia, tekstu wielkimi literami; moduły zegarów w trybie wyścigu na wysokości 348 px sprawdzone renderem `tools/render_console.py` (`--size 1280x348`) dla każdego modułu.
- [ ] Commit `qml: main-menu pages, track map, race strip and the window composition`.

### Task 14: Porty do Dashboard, TimingBridge, status (koordynator)

**Files:** Create `backend/app/dashboard_ports.py`, `backend/app/timing_bridge.py`, `backend/app/status.py` · Modify `main.py` (Dashboard: `set_editable`, `editable`, `level_name`, `set_remote_router`; `handle_button` uwzględnia `editable`), `backend/dash/driver_manager.py` (`rename_config`) · Test `tests/test_dashboard_ports.py`, `tests/test_timing_bridge.py`

- [ ] Testy na prawdziwym `Dashboard` (jak `tests/test_dashboard_controls.py`): nieedytowalny — OK na zwykłym ekranie nie zaznacza slotu, ↑↓ zmienia układ; `ack_pending` przy aktywnym alarmie; `LayoutsPort.add/rename/delete` zmienia `driver_profiles.json` w `tmp_repo`; `LimitsPort.apply` przechodzi przez kontrolkę `limit`; `TimingBridge` po `event/lap_completed` ma `lastLapText`, tyka `lapTimeText`.
- [ ] Commit `app: ports from the shell screens to the dashboard, timing bridge for the race strip`.

### Task 15: Ekrany — menu główne i tryby (agent D)

**Files:** Create `backend/screens/__init__.py`, `factory.py`, `home.py`, `modes.py` · Test `tests/test_screens_home_modes.py`

- [ ] Testy (atrapy portów i trybów): kafle i status; Jazda → `ModeScreen` + `mode.begin`; w trybie: ↑ → `dash.send("Up")`, `text:3` (po `route`) → `config:2`, litera → nic, OK bez alarmu → nic, OK z alarmem → `dash.send("OK")`, ESC → dialog, „Tak” → `mode.end`, powrót do menu, toast z podsumowaniem; Wyścig bez torów → pusty widok z komunikatem; z torem → `replace` na tryb wyścigu; zamknięcie nawigatora w trybie → `mode.end`.
- [ ] Commit `screens: home menu, race track pick and the mode screen`.

### Task 16: Ekrany torów (agent D)

**Files:** Create `backend/screens/tracks.py`, `backend/screens/track_record.py` · Test `tests/test_screens_tracks.py`

- [ ] Testy (repozytorium w pamięci implementujące `TrackRepository`, `FakeTrackSource`, `TrackRecorder` z syntetycznym owalem): lista z wierszami-akcjami i podglądem; szczegóły → zmiana nazwy przez `TextEntryScreen` (konflikt → błąd w polu); usunięcie przez dialog; import (pusto → status źródła; konflikt nazwy → „X 2” i toast); nagrywanie (start/stop, za krótki → `InfoDialog`, dobry → edytor); edytor (←→ przesuwa o krok, ↑↓ zmienia krok, OK ustawia, + kończy, ESC cofa, maks. 4 bramki sektorów) → nazwa → zapis → powrót do listy z toastem; „Ustaw linie od nowa” zapisuje pod tym samym id.
- [ ] Commit `screens: track list, details, pendrive import, recording and the gate editor`.

### Task 17: Ekrany aut, sesji, ustawień (agent D)

**Files:** Create `backend/screens/cars.py`, `backend/screens/sessions.py`, `backend/screens/settings.py` · Test `tests/test_screens_cars_sessions_settings.py`

- [ ] Testy: auta (aktywne oznaczone, zmiana → dialog → `selection.save` + `restarter.restart`, to samo auto → toast); sesje (lista, szczegóły z najlepszym `best`, pusto); ustawienia (profile: aktywacja/dodanie/usunięcie przez porty; układy: dodanie z nazwą, zmiana nazwy, usuwanie ostatniego zablokowane, edytor: `set_editable(True)`, w spoczynku ESC zapisuje i wychodzi, ↑↓ w spoczynku ignorowane; progi: edycja i zapis przez `LimitsPort`; wiadomość wysłana przez `MessagesPort`).
- [ ] Commit `screens: car choice, sessions, settings (profiles, layouts, limits, messages)`.

### Task 18: Złożenie w main() i sprzątanie starego (koordynator)

**Files:** Modify `main.py`, `config.py`, `car/DashContent.qml` (bez starych nakładek), `tools/fake_backend.py`, `.gitignore` · Delete `backend/race/lap_timing_service.py`, `backend/race/track_profile_service.py`, `car/settings_menu.qml`, `car/gps_map.qml`, `car/sensor_list.qml`, `car/driver_profile_menu.qml`, `car/driver_messages.qml` (gdy zastąpione) · Test `tests/test_main_wiring.py` + dostosowanie istniejących

- [ ] `main()` wg spec §10; wejścia → `shell.input_action`; `Dashboard.set_remote_router`; zamknięcie przez `navigator.close()`.
- [ ] Test złożenia: `build_app(...)` (funkcja wydzielona z `main()`, bez okna) tworzy nawigator na menu głównym, nic nie nagrywa, timer nieuzbrojony.
- [ ] Smoke: kopia w scratchpadzie, `CAR_PROFILE=sim`, 15 s, SIGTERM → log bez wyjątków, `drives.db` bez sesji.
- [ ] Commit `main: start on the main menu; modes own sessions and lap timing; old track and timing services removed`.

### Task 19: Rendery wszystkich ekranów i przegląd (koordynator)

- [ ] `tools/render_shell.py --walk` przechodzi skryptem po prawdziwych ekranach (atrapy danych: 3 tory, 4 sesje, 2 auta) i zapisuje PNG każdego kroku; obejrzeć każdy.
- [ ] Przegląd zgodności ze spec i przegląd jakości (2 agentów), poprawki.
- [ ] Strona przeglądu ze zrzutami + jedna komenda przełączenia auta na nową wersję (bez wykonania).

### Task 20: Dokumentacja

- [ ] `docs/architektura-pokladowa.md` (nowe pakiety, przepływ akcji), `docs/koncepcja-menu-glownego.md` (status: zbudowane na gałęzi), `docs/SERVER_INSTRUCTIONS.md` (nowe pola `event/lap_completed`, `display_state.ui.shell`).
- [ ] Commit, push gałęzi `feature/menu-glowne`.
