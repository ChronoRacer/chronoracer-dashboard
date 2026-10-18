# Konsola — ekran pomocniczy car-95: specyfikacja wdrożenia

Data: 2026-09-07. Status: do zatwierdzenia przez zespół, potem `writing-plans`.

Źródło prawdy wizualnej: `docs/design/console-mockup.html` (renderować fragmenty w Chromium z
`docs/design/fonts/local.css`; każdy moduł/ekran ma znacznik `<!-- N ... -->`). Ten dokument
przenosi tamten projekt na wymagania kodu w trzech repozytoriach:

| repo | rola | branch |
|---|---|---|
| `~/dashboard_app` | auto (PySide6 6.8 / QML, Pi 5, ekran 1280×400) | `master` |
| `~/electra-racing-backend` | NestJS, MQTT → socket.io | `production` |
| `~/electra-racing-frontend` | React 18 + Vite + Tailwind, pit-wall | `production` |

Decyzje użytkownika (2026-09-06): wdrażamy wszystkie trzy repo naraz; legacy zostaje **tylko
w gicie** (tag), bez przełącznika w runtime; commity prosto na `master`/`production`; node na Pi
w `~/.local/opt/node` (bez roota).

---

## 1. Cel

Zastąpić obecny ekran auta (`car/DashContent.qml`, trzy równe sloty, alarm jako pasek) trybem
**Konsola**: ekran pomocniczy w konsoli środkowej, czytany w spojrzeniach 1,5–2,5 s, z jednym
zdaniem werdyktu na górze, pięcioma widokami, trzema konfigurowalnymi slotami z modułami o kilku
stylach, przejęciem całego ekranu przy wiadomości z boksu — oraz odbić to 1:1 w mirrorze
pit-wallu.

Nie wchodzi w zakres: tryb „Główny zegar” (osobny artefakt, później), sprzęt TPMS/analog (kanały
`planned` pokazują „brak czujnika”), edycja progów z pit-wallu.

## 2. Kontekst kodu (fakty, na których opiera się plan)

Auto (`~/dashboard_app`):
- Wejście: `main.py:2273` ładuje `car/DashWindow.qml` → `DashContent`. `car/main.qml` jest martwy.
  Context properties: `dashboard` (klasa `Dashboard`) i `admin` (`AdminBackend`) — `main.py:2269-2271`.
- Poziomy nawigacji `main.py:79-92`: `LEVEL_NORMAL=1, LEVEL_SECTION=2, LEVEL_GAUGE_MENU=3,
  LEVEL_SENSOR_LIST=5, LEVEL_SETTINGS=25, LEVEL_DRIVER_PROFILE=26, LEVEL_DRIVER_MESSAGES=27,
  LEVEL_GPS_MAP=28`. `handle_button` `main.py:917-1013`; sygnał `buttonPressed(str)` idzie do QML
  przed obsługą w Pythonie; menu modułu = `gaugeMenuActive[sectionIndex]`.
- Kontrakt modułu: root `Rectangle`, `property int sectionIndex`, właściwości czytane przez
  `_capture_current_slots` (`main.py:672-723`): `selectedSensorKey`, `_keyA`, `_keyB`,
  `selectedSensors`; moduł sam stosuje `dashboard.slotConfigs[sectionIndex].config`;
  `dashboard.report_ui("slotN", state|null)`; `dashboard.layout_changed()` po animacji.
- Dane: `getSensorValues()`/`getSensorAvailable()` (tablica po `sensorIndex`, 13 czujników z
  `sensor_profiles.json`), `sensorValuesByKey()` (świeże klucze, w tym OBD; stale = brak klucza),
  `sensorList` (`key, displayName, sensorIndex, unit, min, warning, alarm, max, alarmDirection`),
  `obdGaugeProfiles()` (`sensor_catalog.OBD_GAUGE_PROFILES`, `_NA = 10**9` = brak progu,
  `byKey: True`). Tick GUI 42 ms; moduły odpytują co 50 ms.
- Historia: `backend/services/chart_service.py` `ChartDataService` — `deque(maxlen=43_200)`
  `(ts, value)` per klucz, `get_chart_data_windowed(key, window_secs, n)` → `[[x_off, v], …]`,
  wystawione jako `dashboard.getChartDataWindowed`. Brak statystyk (min/max/nachylenie).
- Progi: dwa źródła bez wspólnego schematu — `sensor_profiles.json` (13 czujników, edytowalne w
  aucie, jedyne źródło alarmów `OverlayManager`) i `OBD_GAUGE_PROFILES` (kod; alarmy tylko dla
  `obd_rpm`, `obd_coolant_temp`, `obd_intake_temp`; OBD nie generuje overlayów). Kierunek
  `alarmDirection: "high"|"low"`; `min`/`max` = zakres wyświetlania.
- Alarmy: `activeWarnings` = `[{name, sensor_key, value, alarm, over, offline}]` tylko
  `CRITICAL_ALARM` (`main.py:353-386`); `isWarningActive`, `acknowledge_warning()`.
- Wiadomości z boksu: `mqtt_service._handle_command` → `OverlayManager.push_flag(kind, message)`
  z `kind ∈ {green,yellow,red,blue,safety,checkered,pit,info}`; jedna flaga naraz, auto-wygaszenie
  30 s; QML czyta `dashboard.activeFlagOverlay` (`{id, flag_type, message, expires_at, …}`),
  `dashboard.hasFlagOverlay`, `acknowledge_flag(id)`. Brak skrzynki odbiorczej.
  Wychodzące: `driver_messages.qml` (6 zaszytych tekstów) → `send_driver_message`.
- Profile: `backend/services/driver_manager.py`, `driver_profiles.json`
  `profiles.<name>.configs[].slots[] = {module:int, config:{sensorKey|sensors|sensorKeyA/B}}`,
  `activeConfig`; brak `version`; `_MODULE_FILES` (`main.py:64-70`) zduplikowane w
  `main.py:645-649`, `main.py:684-687`, `car/DashContent.qml:9-19`.
- Wyścig: `admin.raceRemaining, raceCountdownStarted, targetLapTime, bestLapTime, positionInClass,
  lastPositionUpdateTs, now, positionDecayDuration, gapAhead, stintStarted, stintElapsedWall`;
  paliwo `dashboard.fuelMain`; okrążenia `dashboard.lapCount/lastLapTime/bestLapTime`.
- `display_state` (`main.py:725-779`): `{driver, configIndex, configName, level, selectedSection,
  seq, ts, gaugeMenu, ui, panels[3], panelNames[3], panelSensors[3], slots[3], availableProfiles,
  availableConfigs}`; publikowane na `…/comm` jako `{type:"display_state", state}` i w telemetrii
  `extra.display_state`. Splash `SplashScreen.qml` z=100000 przez ~3,9 s.
- Fonty: tylko `AspireSCBlackOblique-Regular.ttf` przez `QFontDatabase.addApplicationFont`
  (`main.py:2146-2152`); brak `FontLoader`. Brak testów, brak `tests/`; `pytest` doinstalowany do
  `venv` 2026-09-06. Render offscreen działa: `QT_QPA_PLATFORM=offscreen` + `QQuickView.grabWindow()`.

Serwer (`~/electra-racing-backend`): `comms.subscriber.ts:40-43` → `comms.service.ts:144-148`
`handleDisplayState` — forwarduje `payload.state` bez schematu na socket `carDisplayState`
`{carKey, state, at}`. Przyciski: `POST /cars/:carKey/button` `{key}` → MQTT
`{type:"button", body:{key}, id}`; ack z `seqBefore/seq`. Brak testów (`nest build` tylko).

Pit-wall (`~/electra-racing-frontend`): `src/lib/api.ts:111-123` `DashDisplayState` (wszystko
opcjonalne), `RaceContext.tsx:87-103` (ingest, guard `ts`), `DashMirrorTab.tsx` (650 linii;
`MODULE_BY_IDX` 0–8; `panels` musi mieć długość 3; nieznany indeks → `six_data`),
`DashUiMirror.tsx` (overlaye po `level`; nieznany → `null`), `dashSensors.ts` (klucz → wartość z
`extra`; nieznany klucz nie rzuca). `RemoteTab.tsx` używa `seq`. Testy: `vitest run`.

## 3. Wymagania — auto

### 3.1 Tryb i legacy
- R1. Przed pierwszym commitem: tag `legacy-dash-2026-09-06` na obecnym `master`.
- R2. `DashWindow.qml` ładuje nowy `car/console/Console.qml`. Stare pliki modułów i
  `DashContent.qml` zostają w repo, nieużywane, do osobnej decyzji o usunięciu.
- R3. Splash bez zmian (z=100000).

### 3.2 Powłoka (1280×400)
- R4. Górny pas 44 px: werdykt (lewo, 22 px Saira, kolor stanu, marker 9×20 px tylko gdy stan ≠
  spokój), kontekst (prawo: `profil`, `okr.`, `stint` wg widoku), bez tytułów.
- R5. Obszar widoku 334 px. Belka dolna 22 px: nazwy pięciu widoków (aktywny kością, 2 px
  podkreślenie) + podpowiedź przycisków po prawej (11–12 px, `#4A5762`). W menu i wyborze kanału
  zakładki ukryte, podpowiedź zostaje.
- R6. Tokeny (jedyne kolory w nowym QML): `asphalt #0A0E14, panel #141922, panel2 #161C26,
  bone #E8EDF2, slate #5A6B7A, slateHi #7C8C99, amber #FFA51F, redline #D5261C, fresh #35D07F`,
  reguła `rule rgba(232,237,242,.10)`. Zdefiniowane raz w `car/console/Theme.qml` (singleton).
- R7. Fonty: `assets/fonts/SairaCondensed-{400,500,600,700}.ttf`, `Saira-{400,500,600}.ttf`
  rejestrowane w `main.py` obok Aspire. Rodziny statyczne rejestrują się jako `Saira Condensed`,
  `Saira Condensed Medium`, `Saira Condensed SemiBold`, `Saira Medium`, `Saira SemiBold` — Theme
  wystawia `fontDigits`, `fontDigitsBold`, `fontText`, `fontTextMedium` po nazwie rodziny.
- R8. Etykiety zdaniem, nie wersalikami. Wyjątek: słowo w przejęciu ekranu (`BOKS`, `FLAGA`).

### 3.3 Nawigacja (bez zmiany modelu poziomów)
- R9. `LEVEL_NORMAL`: `Left/Right` = poprzedni/następny widok (kolejność Przegląd · Boks · Stint ·
  Zjazd · Diagnostyka, bez zawijania); `Up/Down` = akcja widoku (Boks: przewijanie historii;
  Stint: poprzedni/następny stint; Zjazd: kursor listy); `OK` = akcja widoku (Przegląd: wejście w
  `LEVEL_SECTION` z `selectedSection=1`; Boks: oznacz „wykonane”; Zjazd: odhacz pozycję;
  Diagnostyka: lista kanałów); `Cancel` = nic; `Menu` = ustawienia. Alarm/flaga konsumują
  `OK/Cancel` przed wszystkim (jak dziś, `main.py:918-930`).
- R10. `LEVEL_SECTION` (tylko w Przeglądzie): `Left/Right` slot, `Up/Down` moduł wg kolejności
  cyklu, `OK` → `LEVEL_GAUGE_MENU`, `Cancel` → zapis układu do aktywnej konfiguracji
  (`saveCurrentConfig`) i powrót do `NORMAL`.
- R11. `LEVEL_GAUGE_MENU`: moduł obsługuje `Up/Down` = czujnik (lub komórka), `Left/Right` = styl
  (moduły ze stylami; pozostałe ignorują). Menu modułu przykrywa cały slot (425×334): tytuł 13 px,
  lista 7 pozycji ~38 px, martwe kanały (`status != live` lub brak świeżej wartości) na końcu,
  wyszarzone, z „brak czujnika”. `OK/Cancel` zamyka (Python, jak dziś).
- R12. Bieżący widok trzymany w `Dashboard.currentView: str` (`overview|pit|stint|stop|diag`),
  notify `viewChanged`, dostępny dla QML i w `display_state.view`.

### 3.4 Rejestr modułów i profile
- R13. Nowa numeracja **1–7 = kolejność przewijania**: `1 nadzor` (`car/console/modules/Nadzor.qml`,
  style 1 liczby+prognoza, 2 wykres), `2 jeden` (`Jeden.qml`, style 1 łuk, 2 drabina,
  3 typograficzny), `3 dwa` (`Dwa.qml`, 1 wiersze, 2 kolumny), `4 cztery` (`Cztery.qml`),
  `5 szesc` (`Szesc.qml`, 1 kafle, 2 lista), `6 opony` (`Opony.qml`), `7 wyscig` (`Wyscig.qml`).
  Jedna tablica `MODULES` w `backend/modules.py` (`[{id, file, name, styles, configKind}]`);
  QML pobiera ją przez `dashboard.moduleRegistry`. Żadnych duplikatów listy.
- R14. Konfiguracja slotu: `{module: 1..7, config: {sensorKey?, sensors?, sensorKeyA?, sensorKeyB?,
  style?: int}}`; `style` domyślnie 1. `_capture_current_slots` czyta dodatkowo `style` z modułu;
  `_restore_sensor_keys` odtwarza `style`.
- R15. Migracja profili przy wczytaniu (`driver_manager._load`), jednorazowa, z zapisem
  `"version": 2`: stare `module` 0→1, 4→1+`style:2`, 7→2, 8→3, 6→4, 3→5, 2→5+`style:2`, 1→6,
  5→7; `config.sensors` liczbowe (indeksy) → klucze przez `sensorIndex`. Plik bez `version` =
  stary. Kopia zapasowa `driver_profiles.json.pre-v2` przed zapisem.
- R16. `panels` w `display_state` = numery 1–7 (długość 3 bez zmian), `panelNames` = nowe nazwy,
  `slots[].config.style` obecne.

### 3.5 Gramatyka wstęgi (komponent `car/console/Band.qml`)
- R17. Właściwości: `value, min, max, warning, alarm, direction ("high"|"low"), warningLo, alarmLo,
  warningHi, alarmHi` (dwustronna, gdy podane), `target` (opcjonalny), `drift` (para
  `{from, to}` lub null), `dense: bool`, `state ("calm"|"warn"|"alarm")`.
- R18. Rysunek (wysokość 19 px; `dense` 12 px bez warstwy dryfu): tor `rgba(bone,.13)` 10 px;
  wypełnienie od zera do wartości — `rgba(bone,.62)` spokój, `amber` warn, `redline` alarm;
  bramki 2 px na całą wysokość +2 px: bursztyn na `warning`, czerwień na `alarm` (dwie lub cztery);
  `target` = trójkącik kości 8×5 px nad torem; dryf = osobny pasek 7 px nad słupkiem, linia 2 px
  od `from` do `to` z nóżką po stronie `from`, rysowany tylko gdy `|to−from| ≥ 4 %` zakresu.
- R19. Stan kanału: `alarm` gdy wartość po złej stronie `alarm`, `warn` gdy po złej stronie
  `warning`, `calm` inaczej; brak progu = zawsze `calm`, bramki niewidoczne. Wartość stale
  (brak klucza w `sensorValuesByKey`) → „—”, wypełnienie 0, cyfra w `slate`.

### 3.6 Moduły (wszystkie 425×334, bez paska tytułu modułu)
Każdy moduł: root `Item`, `sectionIndex`, `style` (int, notify), odczyt wartości przez wspólny
`car/console/SensorFeed.qml` (singleton; odświeża `valuesByKey`, `values`, `avail` co 100 ms z
jednego `Timer`, nie po jednym na moduł), progi przez `dashboard.thresholdFor(key)` (R25).
- R20. **1 · Nadzór**: pasek nazwy czujnika 28 px + jednostka; styl 1: cyfra 118 px kolor stanu,
  kolumna `tempo zmiany` (°/min ze znakiem ▲▼—), `do progu` (`Δ · ≈N min` lub `stabilnie`), ślad
  20 min (`getChartDataWindowed`, 60 pkt), linia progu ostrzegawczego przerywana `slateHi`,
  kropkowana prognoza od „teraz” (70 % szerokości) do przecięcia, podpis `próg za ≈N min`; oś
  `20 min temu · teraz · +8 min`. Styl 2: pasek nazwy + wykres na cały slot (okno 5/20/60 min —
  `Up/Down` w menu przełączają okno, gdy kursor na pozycji „okno”), etykiety `próg` i podłoga.
  Config: `sensorKey`, `style`, `window` (s, domyślnie 1200).
- R21. **2 · Jeden kanał**: pasek nazwy 28 px; wielka cyfra kolor stanu; oba progi podpisane.
  Styl 1 łuk 240° z 48 segmentów (Canvas malowany tylko przy zmianie wartości/stanu, nie co
  50 ms): segmenty do wartości zapalone (kość/bursztyn/czerwień wg strefy), strefy wygaszone
  w swoim kolorze (`opacity .28`), liczby 60/120 na końcach, progi z kreskami, znacznik wartości,
  pastylka trendu. Styl 2 drabina: 30 segmentów pionowych po lewej, progi jako poziome kreski z
  podpisem, cyfra 136 px, pastylka trendu. Styl 3 typograficzny: cyfra 158 px (bez blur — `MultiEffect`
  zabronione w tej wersji; „poświata” = drugi `Text` w kolorze stanu z `opacity .18`
  przesunięty o 2 px), szyna 8 px z zapaloną częścią, strefy w tle, progi jako kreski z podpisem
  nad szyną, końce skali, pastylka trendu. Config: `sensorKey`, `style`.
- R22. **3 · Dwa kanały**: styl 1 wiersze — na wiersz: cyfra 84 px lewo, prawo kolumna
  `nazwa czujnika` 21 px, `do progu`, `tempo`, pod spodem `Band` pełnej szerokości. Styl 2
  kolumny — nazwa 19 px, cyfra 64 px, słupek segmentowy na całą szerokość kolumny (segmenty
  9/12 px), bramki jako linie z wartością progu w prawym brzegu. Config: `sensorKeyA`,
  `sensorKeyB`, `style`.
- R23. **4 · Cztery kanały**: kafle 2×2, rynny 3 px, tło kafla `#0E1219`, nazwa 15 px, cyfra
  66 px + jednostka .32 em na linii bazowej, `Band` pełny (z dryfem). Alarm = obwódka kafla 2 px.
  Config: `sensors[4]`.
- R24. **5 · Sześć kanałów**: styl 1 kafle 2×3 (cyfra 42 px, `Band dense`); styl 2 lista sześciu
  wierszy (nazwa 15 px, cyfra 32 px, `Band dense`). Config: `sensors[6]`, `style`.
- R25. **6 · Opony**: sylwetka MX-5 NC z góry (SVG z makiety, `assets/console/mx5_top.svg`,
  proporcje 1720×3990, koła jako osobne `Rectangle` podświetlane kolorem stanu), cztery wartości
  przy kołach (cyfra 50 px + `bar` .3 em), `Band dense` dwustronna: `alarmLo, warningLo, warningHi,
  alarmHi` z progów TPMS (`tire_pressure_*`, kierunek obustronny — nowe pola `warningHi/alarmHi`
  w `sensor_profiles.json` dla tych czterech kluczy, domyślnie 2.4/2.6 bar; dolne 1.8/1.6),
  `target` z `admin.tireTargets[pos]` (nowa właściwość, domyślnie 2.1, ustawiana komendą MQTT
  `tire_targets {fl,fr,rl,rr}` — R33). Brak sygnału → „—” i koło w `slate`.
- R26. **7 · Wyścig**: sześć sekcji rozdzielonych włosem: `do mety` 40 px (kość; czerwień
  migająca gdy 0), `cel` (`slateHi`) | `najlepsze` z różnicą do celu w etykiecie i odznaką ✓
  konturową gdy `|best−target| ≤ 0.3 s`, `pozycja w klasie` + pasek świeżości
  `rgba(bone,.45)`, `strata do P(n−1)`, `stint`, `paliwo` jako `Band` z bramką na
  `okrążeniach do mety` (`admin.lapsToFlag`, nowa, = `raceRemaining / avgLapSecs`, gdzie
  `avgLapSecs` z `dashboard.lapCount`/czasów lub `targetLapTime` gdy brak okrążeń) i wartością
  `fuelLapsLeft` (`fuelMain % / zużycie na okrążenie`, `admin.fuelPerLapPct`, domyślnie z
  `race_config.json` `fuel_per_lap_pct`, komenda MQTT `fuel_per_lap`). Config: brak.

### 3.7 Progi i statystyki (Python, testowane pytest)
- R27. `backend/thresholds.py` `threshold_for(key) -> dict|None` scala `sensor_profiles.json` i
  `OBD_GAUGE_PROFILES`: `{min, max, warning, alarm, direction, warningHi?, alarmHi?}`; wartości
  `≥ 1e8` → `None`. `Dashboard.thresholdFor(key)` `@Slot(str, result="QVariantMap")`.
- R28. `ChartDataService.stats(key, window_secs) -> dict|None`:
  `{first, last, min, max, n, slope_per_min}`; `slope_per_min` = mediana nachyleń regresji
  liniowej z trzech okien (`window`, `window/2`, `window/4`), `None` gdy `n < 4` lub okno < 30 s.
  `Dashboard.channelStats(key, window_secs)` `@Slot(str, float, result="QVariantMap")`.
- R29. `backend/verdict.py` `compute_verdict(channels, takeover, race) -> {level, text}`:
  `level ∈ {calm, watch, alarm, call}`; kolejność: `alarm` gdy dowolny kanał w alarmie lub
  wymagany kanał offline → `"<Nazwa> <wartość><jednostka> — alarm"`; `watch` gdy kanał w warning
  → `"<Nazwa> <kierunek> — <wartość><jednostka>, <Δ> w <okno>"` (kierunek: `rośnie`/`spada`/
  `poza zakresem`; Δ z `stats`); `watch` gdy polecenie z boksu niewykonane → `"Polecenie z boksu
  czeka na wykonanie"`; `call` przez 2 s po potwierdzeniu (`"Boks potwierdził — <treść>"`);
  inaczej `calm` → `"Wszystko w normie"`. Najgorszy kanał wybiera `(level, |odległość od progu|/
  zakres)`. Tekst maks. 60 znaków, ucinany wielokropkiem.
- R30. Prognoza (`backend/projection.py`): `eta_minutes(last, slope_per_min, threshold, direction)`
  → minuty do progu gdy nachylenie prowadzi ku progowi i `|slope| ≥ 0.02 · zakres/min`, inaczej
  `None`. Dryf znaczący gdy `|last − first| ≥ 0.04 · (max − min)`.

### 3.8 Przejęcie ekranu i skrzynka (`car/console/Takeover.qml`, `backend/inbox.py`)
- R31. Każda nowa flaga (`activeFlagOverlay.id` zmienił się): sekwencja — 180 ms pole
  `#FFF3DC` (noc: bursztyn) → pole (dzień) `amber` z tekstem `#0A0E14` / ramka 9 px (noc) na
  `#150E02` z tekstem `amber` → oddech `opacity` 1↔.62 co 1,15 s aż do `OK`/`Cancel`
  (`acknowledge_flag`) lub wygaśnięcia 30 s. Flagi wyścigowe: pole w kolorze flagi (czerwona
  `redline`, żółta/safety `#FFD700` z tekstem ciemnym, zielona `#1A6B35`, niebieska `#1A4A80`,
  szachownica `#111` + `FINISH`), bez wariantu nocnego. Kicker `BOKS`/`FLAGA`/
  `BOKS · NIEPOTWIERDZONE`, treść 66 px Saira 600 wyśrodkowana (max 26 ch/linia, 2 linie),
  stopka `OK — potwierdź`. Po `OK`: 1,2 s pole `fresh` z `POTWIERDZONE` / `Boks wie, że dotarło`.
- R32. Skrzynka `dashboard.inbox` (`QVariantList`, max 50, nowsze pierwsze):
  `{id, ts, kind ("info"|"pit"|"flag"), text, acked: bool, done: bool, outgoing: bool}` —
  każde `push_flag` z wiadomością dodaje wpis; `acknowledge_flag` ustawia `acked`; wychodzące
  `send_driver_message` dodają `outgoing: true`. `OK` w widoku Boks na pozycji 0 → `done`.
  Persist w `inbox.json` (atomowo), czyszczone przy `race_clear`.
- R33. Nowe komendy MQTT (`mqtt_service._handle_command`): `tire_targets {fl,fr,rl,rr}`,
  `fuel_per_lap <pct>`, `view <overview|pit|stint|stop|diag>` (ustawia `currentView`), `night <0|1>`.
- R34. Jasność: `Dashboard.nightMode: bool`, `ui_settings.json` (`{"night": bool}`), pozycja
  w menu „Jasność: Dzień/Noc”, komenda `night`.

### 3.9 Widoki (`car/console/views/*.qml`)
- R35. **Przegląd** (`OverviewView.qml`): trzy `slot-live` 416×334 (rynny 10 px asfaltu, promień
  8 px, obrys 1 px `rgba(bone,.07)`), wybrany slot obrys 3 px `amber` w `LEVEL_SECTION`; loader
  modułu bez animacji przesuwu (zamiana źródła natychmiastowa, potem `layout_changed()`).
- R36. **Boks** (`PitView.qml`): ostatnia niewykonana wiadomość 52 px z lewą krawędzią 7 px
  `amber` (po `done` krawędź znika, tekst `slateHi`), metadane `HH:MM · potwierdzone o HH:MM` /
  `niepotwierdzone`; historia 4 wiersze 24 px (`outgoing` kursywą z `→ wysłane:`); `Up/Down`
  przewija; `OK` = `done`.
- R37. **Stint** (`StintView.qml`): trzy kolumny — tempo (`średnia`, `najlepsze`, `rozrzut`
  std-dev, `l / okr.`), zakres w stincie (cztery kanały z `config` stintu: domyślnie
  `obd_coolant_temp, obd_intake_temp, obd_lambda_o2, obd_module_voltage` — `Band` z dryfem
  = `min→max` z `stats(key, stintElapsed)`), „co się ruszyło” (cztery największe |Δ| względem
  zakresu). Dane okrążeń z `dashboard.gpsLapTimes` gdy są, inaczej sekcja tempa pokazuje „—”.
  `Up/Down` = poprzedni stint (tylko bieżący w tej wersji; przyciski bez efektu).
- R38. **Zjazd** (`StopView.qml`): wchodzi automatycznie gdy `obd_vehicle_speed < 3` przez 5 s
  przy `stintStarted`, wychodzi po `Cancel` lub gdy prędkość > 20 przez 3 s. Zegar postoju
  118 px (kość; `amber` gdy > cel `admin.pitTargetSecs`, domyślnie 80 s, komenda `pit_target`),
  `cel M:SS · zapas N s`; lista „boks zamówił” = wpisy `inbox` `kind ∈ {pit, info}` od ostatniego
  wjazdu, `OK` odhacza (pole `done`), odhaczone `fresh`.
- R39. **Diagnostyka** (`DiagView.qml`): wiersze `{name, state ∈ {ok, off, bad}, detail}` z
  `dashboard.diagRows` (`QVariantList`, odświeżane co 2 s): OBD/CAN (liczba świeżych kluczy
  `obd_*` + wiek najnowszego), poll diagnostyczny (wiek `obd_short_fuel_trim`), moduł przedni/
  tylny (`planned` → `off`, „brak węzła CAN”), TPMS (`bad` gdy brak ramki > 600 s, „brak ramki
  od N min”; `off` gdy nigdy), GPS (`GPS_ENABLED`), modem/Wi-Fi (`networkName`, `signalStrength`),
  łącze z boksem (`serverConnected`, `outbox` = `mqtt_service.outbox_depth()` — nowa metoda).
  `ok` = `fresh`, `bad` = `redline`, `off` = `#3A434E` (widok na postoju, kolor dozwolony).
- R40. **Menu** (`settings_menu.qml` przerysowane w nowym języku, ta sama lista + `Tryb ekranu:
  Konsola` (jedyna opcja, „Główny zegar” wyszarzony) + `Jasność`), wiersze 18 px z wartością po
  prawej; prawy panel z opisem wybranej pozycji. Pozostałe overlaye (`sensor_list`,
  `driver_profile_menu`, `gps_map`, `driver_messages`) zostają funkcjonalnie, tylko tokeny
  kolorów/fontów podmienione na `Theme`.

### 3.10 `display_state`
- R41. Nowe pola (dodatkowe, wszystkie stare zostają): `mode: "console"`, `view`,
  `verdict: {level, text}`, `takeover: {id, kind, text, state ∈ {pending, acked, none}} | null`,
  `night: bool`, `cycleOrder: [1..7]`, `slots[].config.style`, `moduleRegistry:
  [{id, name, styles}]`. `panels` = numery 1–7.
- R42. Każda zmiana `currentView`, werdyktu (tekst), `takeover.state`, `night` → `_schedule_display_publish()`.

### 3.11 Wydajność i weryfikacja
- R43. Jeden `Timer` 100 ms w `SensorFeed` zamiast 50 ms na moduł; `Canvas` przemalowywany tylko
  na zmianę wartości (porównanie po zaokrągleniu do 0,5 % zakresu). Zero `MultiEffect`/`ShaderEffect`.
- R44. Harness `tools/render_console.py`: `QT_QPA_PLATFORM=offscreen`, `FakeDashboard`/`FakeAdmin`
  (QObject z tymi samymi właściwościami/slotami co produkcyjne — wspólna lista nazw w
  `tools/fake_backend.py`, test pytest sprawdza, że każda nazwa z `Console.qml`+moduły istnieje
  w prawdziwym `Dashboard`), scenariusze JSON (`docs/design/scenarios/*.json`: `calm`, `drift`,
  `takeover_day`, `takeover_night`, `flag_red`, `pit`, `stint`, `diag`, `menu`, `picker`, po
  jednym na moduł i styl) → PNG do `docs/design/renders/`. Każde zadanie UI kończy się renderem
  i oględzinami PNG.
- R45. Testy pytest w `tests/`: `thresholds`, `chart_service.stats`, `projection`, `verdict`,
  `driver_manager` migracja, `inbox`, `modules` rejestr, `display_state` kształt, `fake_backend`
  zgodność nazw. Uruchamiane `./venv/bin/python -m pytest -q`.

## 4. Wymagania — serwer
- R46. `handleDisplayState` bez zmian w logice; dodać typ `DisplayState` (opcjonalne pola z R41)
  w `src/comms/display-state.types.ts` i test jednostkowy (jest), że payload z nowymi polami
  przechodzi do `emitCarDisplayState` niezmieniony.
- R47. Nowe endpointy: `POST /cars/:carKey/view {view}`, `POST /cars/:carKey/tire-targets
  {fl,fr,rl,rr}`, `POST /cars/:carKey/fuel-per-lap {pct}`, `POST /cars/:carKey/pit-target
  {seconds}`, `POST /cars/:carKey/night {night}` → MQTT typy z R33 (`comms.service.ts` wzorzec
  `saveLayout`), z ack `id`.
- R48. `npm run build` przechodzi; nowe testy `jest` (dodać `@nestjs/testing` jeśli brak) dla
  serwisu comms.

## 5. Wymagania — pit-wall
- R49. `DashDisplayState` rozszerzony o pola z R41. `DashMirrorTab` renderuje `ConsoleMirror`
  gdy `displayState.mode === 'console'`, inaczej dotychczasowy mirror (dla starych aut/wersji).
- R50. `src/modes/race/console/`: `ConsoleMirror.tsx` (pas werdyktu, zakładki, obszar widoku),
  `ConsoleSlots.tsx`, moduły `Nadzor.tsx, Jeden.tsx, Dwa.tsx, Cztery.tsx, Szesc.tsx, Opony.tsx,
  Wyscig.tsx` w stylach z `docs/design/console-mockup.html` (CSS przeniesione do
  `console.css`, jednostka `--u` z container queries jak w makiecie), `Band.tsx`,
  `Takeover.tsx`, widoki `PitView, StintView, StopView, DiagView`, `MenuMirror`. Wartości z
  `extra` przez `dashSensors.resolveSensor`; progi z `definitions` (`min/warning/alarm/max/
  alarmDirection`), historia dla śladów z `useTelemetryHistory` (ostatnie 20 min z bufora
  `RaceContext`, który już backfilluje).
- R51. Pit-wall może przełączać widok auta (`Cars.setView`), ustawiać cele opon, zużycie paliwa,
  cel postoju i tryb nocny (zakładka Pit / Remote — kontrolki z ack jak `save view`).
- R52. `vitest`: testy `Band` (stan/pozycje bramek), `verdictText` (dla mirror spójny z autem —
  tekst przychodzi z auta, mirror nie liczy własnego), `ConsoleMirror` renderuje 3 sloty i
  takeover; `tsc && vite build` przechodzi.

## 6. Kolejność wdrożenia (cztery plany)
1. `plan-1-car-core.md` — Python: tag legacy, fonty, `modules.py`, migracja profili, `thresholds`,
   `stats`, `projection`, `verdict`, `inbox`, nowe komendy MQTT, `display_state`, `diagRows`,
   `SensorFeed`-owe sloty API, testy pytest, `fake_backend` + harness renderu.
2. `plan-2-car-ui.md` — QML: `Theme`, `Band`, powłoka, sloty, siedem modułów ze stylami, menu
   modułu, widoki, takeover, menu ustawień; każde zadanie z renderem PNG.
3. `plan-3-backend.md` — typy, endpointy, testy, build.
4. `plan-4-frontend.md` — `ConsoleMirror` i moduły, testy, build.
Plany 3 i 4 mogą iść równolegle z 2 po zakończeniu 1 (kontrakt `display_state` ustalony w 1).

## 7. Otwarte ryzyka
- Czytelność 42 px w kaflach 2×3 i 62 % wypełnienia obok cyfry — do sprawdzenia na fizycznym
  ekranie po wdrożeniu; parametry w `Theme`.
- Kanały `planned` (TPMS, olej, skrzynia) — moduły pokazują „brak czujnika”; Opony i część
  Diagnostyki będą puste do czasu sprzętu.
- Automatyczne wejście w Zjazd opiera się na prędkości OBD; bez GPS nie odróżnimy alei od
  zatrzymania na torze — komenda `view stop` z pit-wallu jest drogą awaryjną.
