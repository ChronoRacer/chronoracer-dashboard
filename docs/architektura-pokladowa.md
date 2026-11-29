# Aplikacja pokładowa: jak działa od auta do ekranu

Stan na 2026-10-19 (`master`), auto: Toyota Corolla 2.0 hybrid (2023). Dokument opisuje tylko
część pokładową i to, co wystawia na zewnątrz.

## Mapa

```
auto (moduły ABS / silnik / hybryda)
  │ CAN 500 kbps ↔ vLinker FS (ELM327 + chip USB FTDI) ↔ USB ↔ Raspberry Pi
  ▼
① ToyotaPollService   pyta po kolei, dekoduje bajty na liczby           ~6 Hz na kanał
② TelemetryBus        ogłasza "sensor/<klucz>" = wartość (i "obd/raw" = surowe bajty)
③ StateStore          ostatnia wartość + czas jej przyjścia, w RAM
  ├─ ④ ekran (QML)    czyta co 42-50 ms
  ├─ ⑤ zapis lokalny  każda wartość → obd_logs/drives.db (+ CSV co 5 s) — domyślnie wyłączony
  └─ ⑥ Kafka          każdy odczyt, batch co 0,5 s → Chronoracer (KAFKA_ENABLED=1)

⑦ Kafka ← Chronoracer  flagi i komunikaty operatora (topic `event`) → szyna → ekran kierowcy
```

Każdy etap ma własne tempo. Każdy czytelnik widzi najwyżej tyle, ile przyszło z auta, i najwyżej
tyle, ile sam czyta. Ekran odświeża się 24 razy na sekundę, ale nowa liczba pojawia się tylko tyle
razy, ile razy zapytano auto. Chronoracer dostaje każdy odczyt, w paczkach co pół sekundy.

## ① Odczyt z auta: `backend/data_sources/toyota_poll_service.py`

### Gdzie są dane: moduły (sterowniki)

Auto to kilkadziesiąt małych komputerów połączonych siecią CAN, każdy pod własnym adresem. Wartość
zna tylko ten moduł, do którego podpięty jest czujnik.

| adres | moduł | co od niego bierzemy |
|---|---|---|
| 7B0 | ABS/VSC | kąt kierownicy, ciśnienie hamulca, włącznik stopu, prędkości 4 kół, przeciążenia |
| 7A1 | wspomaganie kierownicy | moment na kierownicy |
| 7C0 | zestaw wskaźników | paliwo w baku (usługa 22, `221022`) |
| 7DF | „do wszystkich” (standard OBD) | odpowiadają silnik (7E8) i hybryda (7EA): pedał, obroty, prędkość, temperatury, bateria |

Bramka (gateway) Toyoty blokuje na gnieździe OBD ruch między modułami, więc nie da się go
podsłuchiwać jak w MX-5. **O każdą wartość trzeba zapytać.**

### Dwa „języki” pytań

- **OBD Mode 01**: standard ustawowy, taki sam w każdym aucie. Pytanie np. `0149` (pedał gazu),
  zawsze na adres 7DF. Na Corolli pytania kierowane bezpośrednio pod 7E0/7E2 zostają bez odpowiedzi.
- **Usługa Toyoty 21**: język testera serwisowego. Pytanie np. `2106` (blok 06) pod adres 7B0.
  ABS nie odpowiada na standardowe OBD.

Trzeci język, **usługa 22 (UDS)**, zestawienie wszystkich trzech, pełna lista modułów i czasy
odpytywania są w [`pozyskiwanie-danych.md`](pozyskiwanie-danych.md).

### Jedno pytanie, bajt po bajcie

```
Pi → vLinker:   "21061\r"          usługa 21, blok 06, "spodziewaj się 1 ramki odpowiedzi"
vLinker → auto: ramka CAN do 7B0
auto → vLinker: ramka CAN z 7B8
vLinker → Pi:   "6106808071C3\r>"
```
`61 06` = „odpowiedź na 21/06”; `71 C3` = 0x71C3 = 29123; (29123 − 32768) × 0,1 = **−364,5°**.
Znak `>` oznacza, że vLinker jest gotowy na kolejne pytanie.

### Tabele FAST i SLOW

Każdy wiersz: adres, pytanie, liczba ramek odpowiedzi, przepis „bajty → wartość”.

```python
FAST = [   # pytane w KAŻDYM cyklu
    (0x7B0, "2106", 1, lambda d: {"steering_angle": (_u16(d, 2) - 0x8000) * 0.1}),
    (0x7B0, "2104", 2, ...brake_pressure_raw...),
    (0x7B0, "2103", 1, ...wheel_speed_fr/fl/rr/rl...),
    (0x7B0, "2105", 1, ...accel_long / accel_lat...),
    (0x7DF, "0149", 1, ...accel_pedal (przeskalowane 0-100 %)...),
    (0x7DF, "010D", 1, ...speed...),
    (0x7DF, "010C", 1, ...rpm...),
]
SLOW = [   # w każdym cyklu JEDNA pozycja, po kolei (17 pozycji: temperatury, bateria, paliwo, ...)
    ...
]
```

„Szybkie” i „wolne” to tylko nasza decyzja, jak często pytać. Z autem nie ma to nic wspólnego.

### Pętla i skąd „6 Hz”

```python
while self._running:
    slow = self._next_slow()
    for item in FAST + [slow]:
        data = self._request(item)    # ATSH przy zmianie modułu, wyślij pytanie, czekaj na ">"
        self._publish(item, data)     # bajty → liczba → bus
```

Pytania idą **jedno po drugim**, bo vLinker obsługuje jedno naraz. Cykl to ~10 wymian (8 pytań
i 2 przełączenia adresu), każda trwała ~17 ms. Wychodzi ~170 ms na cykl, czyli **~6 cykli na sekundę**:
każdy kanał z FAST odświeża się ~6 razy na sekundę, a pozycja z SLOW co ~3 s. Sam kąt
kierownicy, bez niczego innego, dałby ~60 razy na sekundę.

Dźwignie przyspieszenia:
- **krótsza wymiana**: ~16 ms to domyślny bufor chipa FTDI w vLinkerze, a nie czas auta. Tryb niskich
  opóźnień jest już włączony w kodzie, ale efektu jeszcze nie zmierzono na aucie (`tools/toyota_speed_bench.py`);
- **mniej wymian**: kilka parametrów OBD w jednym pytaniu, mniej przełączeń adresu, część kanałów
  co drugi cykl.

## ② TelemetryBus: `backend/data_bus/telemetry_bus.py`

Odpytywanie działa w osobnym wątku, żeby ekran się nie zacinał, gdy czekamy na auto. Serwis tylko
ogłasza nową wartość:
```python
bus.publish("sensor/steering_angle", -34.5)
```
Bus woła po kolei każdego, kto zapisał się na ten temat albo jego prefiks (`sensor/`). Serwis auta
nie wie nic o ekranie ani o serwerze. **Tu przebiega granica wymiany auta:** inne auto = inny
serwis, który publikuje te same nazwy `sensor/...`.

## ③ StateStore: `backend/data_bus/state_store.py`

Słownik w RAM: klucz → **ostatnia** wartość + czas jej przyjścia. Historii nie ma, a po
wyłączeniu zasilania wszystko znika. Na dysk trafia tylko to, co zapisze log.

## ④ Ekran: QML

QML to język interfejsu biblioteki Qt: HTML, CSS i JS w jednym pliku. Powiązania (bindingi)
przerysowują element same, gdy zmieni się wartość, od której zależy.

Python wystawia ekranowi view modele (`backend/viewmodels/`, rejestrowane w
`backend/app/bootstrap.py`):
```python
engine.rootContext().setContextProperty("dash", dash)        # zegary, sloty, układy, tryb nocny
```
`dash.values` to słownik świeżych odczytów po kluczu, odświeżany co 42 ms ze StateStore; wartość
starsza niż 30 s z niego znika, więc moduł pokazuje „—”. Moduły są z nim powiązane bindingiem,
żaden nie odpytuje Pythona sam.

Budowa ekranu:
```
frontend/
  DashWindow.qml             okno na HDMI-A-1, 1280×400
  components/                części tylko okna: SplashScreen, RaceStrip (pasek okrążeń, tylko Wyścig)
  common/                    wspólne dla kilku gałęzi: Theme (kolory, fonty)
  dash/
    DashView.qml             zegary: 3 sekcje + alarmy i flagi — Jazda/Wyścig i edycja układu
    OperatorMessage.qml      flaga albo komunikat operatora na całym ekranie zegarów (⑦)
    OperatorStrip.qml        pozostałe komunikaty operatora: dzielony pasek nad zegarami (⑦)
    modules/                 kafelki do slotów: SingleGauge (okrągły zegar), SingleGaugeV2,
                             TwoSlot, FourGauges (4 kafle), SixData, TirePressure, MapSlot
  menu/
    MenuView.qml             menu główne: strona + dialog + toast nad nią
    components/              części tylko MenuView: Header, HintBar, Toast, ConfirmDialog, MessageDialog
    common/                  wspólne dla kilku stron: TrackMap
    pages/                   szablony stron (treść daje backend/screens/): HomePage, MenuPage,
      list/                  ListPage, TextEntryPage, ValuePage, TrackPage, RecordPage, GateEditorPage,
                             LayoutEditorBar; list/ = części ListPage: DataTable, DetailPanel
```
Drzewo = zależności: komponent leży obok podfolderu z tym, z czego się składa; `common/`
pojawia się na tym poziomie, na którym coś jest wspólne. Moduły QML (`qmldir`): `common`,
`dash`, `menu`; części importowane katalogiem (`import "components"`).
Kontekst QML: `dash` (zegary i sloty), `alerts` (alarmy czujników), `gps` (pozycja,
okrążenia), `connectivity` (Wi-Fi i łącze z boksem,
sonda w osobnym wątku), `menu` (stan menu, `backend/menu/bridge.py`), `timing` (pasek okrążeń,
`backend/app/timing_bridge.py`), `operatorMessages` (flagi i komunikaty operatora,
`backend/viewmodels/operator_messages.py`, patrz ⑦).

Slot to `frontend/dash/GaugeSlot.qml` (ramka, `Loader` z modułem, animacja zmiany); `DashView.qml`
ma ich trzy z `Repeater`. Każdy moduł dziedziczy z `modules/ModuleBase.qml`, które daje mu
`sectionIndex`, `menuActive`, `values` oraz obieg konfiguracji: moduł binduje `currentConfig`
do swojego stanu (np. `{"sensorKey": ...}`), a baza zgłasza każdą zmianę do Pythona
(`dash.set_slot_config`); w drugą stronę `applyRequested(cfg)` przychodzi przy załadowaniu i przy
zmianie układu. Python nigdy nie czyta drzewa QML. Menu modułu (wybór kanału po OK w edytorze
układu) rysuje jeden komponent, `modules/ChannelPicker.qml`: nagłówek, lista wierszy z żywym
odczytem, podpowiedź klawiszy; moduł daje mu tylko listę, bieżący indeks i ewentualnie własne
kontrolki (komórki 1–4, TOP/BOTTOM, karty MIN/MAX) i odbiera `picked(index)`.

Drugi, nowszy projekt zegarów („konsola”: 5 widoków, 7 modułów ze stylami, menu modułu w trzech
krokach) jest w historii gita (`git show f5b3be8:archive/console/README.md`) i nie jest wpięty.
Z konsoli w użyciu zostały `Theme.qml` (dziś w `frontend/common/`) i reguły menu modułu
(`backend/dash/module_menu.py`).

## Menu główne, tryby i sesje (2026-10-07)

Projekt: `docs/specs/2026-10-07-menu-glowne-design.md` (wymagania kierowcy:
`docs/koncepcja-menu-glownego.md`).

Aplikacja startuje na **menu głównym** (Jazda, Wyścig, Tory, Samochód, Sesje, Ustawienia). Nic nie
startuje samo: żaden tryb, żaden zapis sesji, pomiar okrążeń rozbrojony. Źródła danych auta
(OBD, RaceBox) łączą się od razu — to nie tryb.

```
klawiatura ─► InputSource ─► akcje ("Up", "OK", "text:a", "config:+1")
                                 ▼  (wątek GUI)
                     MenuBridge ─► Navigator ─► route() ─► ekran na wierzchu
                                    stos ekranów (Python)      │ zależy tylko od kontraktów:
                                                               ├─ Mode (DriveMode / RaceMode)
                                                               │    ├─ SessionManager ─► SessionRecorder[]: DriveStore, RawSampleRecorder
                                                               │    └─ LapTimer: GateLapTimer ◄─ GpsFeed ◄─ RaceBox event/gps_sample
                                                               ├─ TrackRepository (SQLite) ◄─ TrackSource (pendrive) / TrackRecorder
                                                               └─ porty do zegarów: DashPort, profile, układy, progi, wiadomości
```

- **Ekrany w Pythonie** (`backend/menu/` szkielet, `backend/screens/` ekrany aplikacji): każdy
  ekran ma stan i obsługę klawiszy, a QML (`frontend/menu/`) rysuje tylko słownik `view()`. Testy bez Qt.
- **Tryb = tylko jazda**: w Jeździe i Wyścigu klawisze zmieniają układ (↑↓, 7/9, cyfry 1–8),
  potwierdzają alarm (OK/ESC, gdy jest) albo pytają o koniec (ESC bez alarmu, +). Edycja zegarów jest
  wyłącznie w Ustawienia › Układy zegarów (`Dashboard.set_editable`).
- **Sesja = tryb**: wejście do trybu otwiera sesję (`kind` jazda/wyścig, auto, tor), wyjście —
  albo zamknięcie aplikacji — ją zamyka. Wyścig uzbraja `GateLapTimer` torem wybranym na starcie.
- **Tor = bramki a→b + linia środka** (`backend/tracks/`): start = meta, do 4 bramek sektorów
  (S1…S5). Nagrywanie przejazdem (ślad → bramki strzałkami → nazwa), import z pendrive’a
  (`tracks/*.json`, format `electra-track` v1), stara baza torów migruje się sama.
- **Pomiar okrążeń** (`backend/timing/`): przecięcie odcinka ruchu z bramką, tylko do przodu, czas
  interpolowany między próbkami 25 Hz (czas GPS z RaceBoxa), delta do najlepszego po linii środka.
  Zdarzenia na szynie: `event/lap_started`, `event/sector_crossed`, `event/lap_completed`
  (z listą `sectors` i `certain`), `event/timing_reset`. Okrążenie niepewne (dziura GPS nad linią,
  sektor dwa razy, > 1,5 długości toru) nigdy nie jest najlepsze — ani na pasku, ani w Sesjach.
- **Auto** wybiera się tylko z menu (`state/car_selection.json`); zmiana = ponowne uruchomienie procesu.
  `CAR_PROFILE` w środowisku ma pierwszeństwo.
- Złożenie wszystkiego: `backend/app/wiring.py` (`build_menu`), wołane z `main()`.

Podgląd wszystkich ekranów bez auta: `tools/walk_menu.py OUT_DIR` (prawdziwe ekrany i zegary,
symulowane okrążenia GPS, dane demo) albo `tools/render_menu.py SCENARIUSZ OUT.png`
(stany przykładowe z `tools/make_menu_scenarios.py`; bez argumentów wypisuje ich nazwy).

## Profile kierowców: `state/driver_profiles.json` + `backend/dash/driver_manager.py`

```
profil kierowcy ("Corolla", ...)
 └─ konfiguracje, max 5 ("Jazda", "Silnik", "Dynamika")    ← klawisze 7/9, 1-5
     └─ 3 sloty: {"module": 1-8, "config": {kanały, styl}}
```
Numery modułów rozwiązuje `backend/dash/modules.py` (np. 1 = Nadzór → `modules/SingleGauge.qml`,
4 = Cztery kanały → `modules/FourGauges.qml`). `DashViewModel` trzyma trzy sloty (`slotConfigs`:
moduł + konfiguracja); okno ładuje moduły według `dash.sectionModuleIds`, moduł dostaje swoją
konfigurację przez `applyRequested` i zgłasza każdą zmianę przez `dash.set_slot_config`.
Zapis układu (`saveCurrentConfig`) bierze to, co moduły ostatnio zgłosiły.

Plik ma `"version": 3`. Starsze wersje aplikacja migruje sama przy starcie, z kopią obok
(`state/driver_profiles.json.pre-v2` / `.pre-v3`): v2 → v3 zmienia nazwy kanałów na nowe.

Opis kanału (nazwa, jednostka, zakres) pochodzi z `backend/channels/definitions.py`, a progi
ostrzeżenia i alarmu z profilu auta (`cars/<auto>.json` + `state/car_limits.json`); łączy je
`backend/channels/registry.py` (sekcja „Profil auta i kanały”).

## Pliki danych: `config/`, `cars/`, `state/`

Trzy katalogi, trzy cykle życia. Kod (`backend/`, `frontend/`) niczego w sobie nie zapisuje.

| katalog | co | kto zapisuje | w git |
|---|---|---|---|
| `config.py` | ustawienia sprzętu i infrastruktury (ekran, CAN, RaceBox, Kafka), nadpisywane zmiennymi środowiska | programista | tak |
| `cars/` | `<auto>.json`: profil auta — źródła danych i domyślne limity kanałów | programista | tak |
| `state/` | wszystko, co aplikacja zapisuje w trakcie pracy (poniżej) | aplikacja | nie (`.gitignore`) |

Zawartość `state/` (`backend/app/state_dir.py`, `STATE_FILES`):

| plik | co | moduł |
|---|---|---|
| `driver_profiles.json` | profile kierowców i układy ekranu; kopie `.pre-v2` / `.pre-v3` sprzed migracji | `backend/dash/driver_manager.py` |
| `car_limits.json` | progi ostrzeżeń i alarmów zmienione z ekranu (Ustawienia › Progi), nakładane na `cars/<auto>.json` | `backend/cars/profile.py` |
| `car_selection.json` | auto wybrane w menu | `backend/cars/selection.py` |
| `ui_settings.json` | ustawienia ekranu auta: tryb nocny (Ustawienia › Tryb nocny przyciemnia cały ekran) | `backend/dash/ui_settings.py` |
| `sensor_profiles.json` | wycofany 2026-10-06; przy starcie migrowany raz do `car_limits.json` i przemianowany na `.migrated` | `backend/channels/registry.py` |

Katalog wskazuje `STATE_DIR` w `config.py` (domyślnie `state/`, względem korzenia repo; może być
ścieżka bezwzględna). `main()` tworzy go przy starcie i przenosi do niego pliki, które po
aktualizacji zostały luzem w korzeniu (tak leżały do 2026-10-20); pliku już obecnego w `state/`
nie nadpisuje. Każdy moduł dostaje swoją ścieżkę z `bootstrap.py`; gołe nazwy w modułach są
tylko domyślne dla testów, które pracują w pustym katalogu tymczasowym.

Bazy SQLite leżą osobno: `obd_logs/drives.db` (sesje, okrążenia, próbki) i
`tracks/track_profiles.db` (tory); oba poza git.

## Sterowanie: `backend/inputs/` (`base.py` + `keyboard.py` + `window.py`)

Każde źródło sterowania (dziś klawiatura USB, w przyszłości np. przyciski Zigbee albo na kierownicy)
implementuje ten sam kontrakt `InputSource`: `start()`, `stop()` i wysyła akcje z jednego słownika:
`Up`, `Down`, `Left`, `Right`, `OK`, `Cancel`, `Menu`, `config:+1`, `config:-1`, `config:<n>`, a od
2026-10-07 także **akcje tekstowe** `text:<znak>`, `text:space`, `text:backspace`. Akcje trafiają do
ekranu na wierzchu menu (`MenuBridge.input`), nie wprost do zegarów; ekran nie wie, skąd przyszły.
Litery dostaje tylko ekran z aktywnym polem tekstowym; gdzie indziej litery nic nie robią,
Backspace działa jak ESC, a cyfry 1–8 wybierają układ (`backend/menu/router.py`). Akcje spoza
słownika są odrzucane. Które źródła działają, ustala `INPUTS` w `config.py` (np. `INPUTS=keyboard`).
Nowe źródło = klasa z `start/stop` + wpis w `SOURCES`.

Klawiatura czyta klawisze bezpośrednio z `/dev/input`, ze **wszystkich** podłączonych klawiatur naraz
(blok numeryczny + pełna klawiatura do nazw):

| klawisz | działanie |
|---|---|
| strzałki ↑ ↓ ← → | góra / dół / lewo / prawo (cyfry 8/2/4/6 bloku nic nie robią); w trybie ↑ / ↓ = poprzedni / następny układ |
| Enter, 5 (blok) | OK |
| 0 (blok), Esc | Cancel |
| +, Tab | Menu |
| 7 / 9 (blok) | poprzedni / następny układ |
| 1-8 (górny rząd) | w polu tekstowym cyfra; poza nim konkretny układ |
| litery, Shift, CapsLock, spacja, `- _ . , ( )` … | w polu tekstowym znak; poza nim nic |
| prawy Alt + a c e l n o s x z | ą ć ę ł ń ó ś ź ż |
| Backspace | w polu tekstowym usuwa znak; poza nim Cancel |

**Na biurku bez Pi (laptop, od 2026-11-21).** `/dev/input` istnieje tylko na Linuksie, więc na
laptopie źródło `keyboard` nie odczyta niczego i dash zostałby w menu głównym. Służą do tego dwa
przełączniki, oba domyślnie wyłączone:

- `INPUTS=window` (`backend/inputs/window.py`): klawisze naciśnięte w oknie aplikacji stają się tymi
  samymi akcjami według tabeli wyżej. Znak w polu tekstowym jest taki, jaki wpisał układ klawiatury
  systemu. W aucie zostaje `keyboard`: oba źródła naraz na Pi liczyłyby każde naciśnięcie dwa razy.
- `DASH_WINDOWED=1`: dash jest zwykłym oknem 1280×400 z paskiem tytułu, a nie pełnym ekranem bez
  ramki, więc może stać obok przeglądarki (`show_dash_window` w `backend/app/bootstrap.py`).

```sh
CAR_PROFILE=symulator INPUTS=window DASH_WINDOWED=1 ./venv/bin/python main.py
```

## Ustawienia z menu

Każde ustawienie kierowcy przechodzi przez port (`backend/app/ports.py`) do swojego właściciela,
bez pośrednika: progi kanałów → `ChannelRegistry.set_limit` (zapis do `state/car_limits.json`,
zegary i alarmy odświeżają się przez `registry.on_change`), układ ekranu → `DashViewModel.apply_layout_action`
(także z klawiszy ↑↓ i cyfr w trybie jazdy; odrzucany przy otwartym menu), tryb nocny → `DashViewModel.set_night`
(`state/ui_settings.json`), profile i układy → `DriverManager`. Zdalnych ustawień nie ma: z Chronoracera
przychodzą do auta tylko flagi i komunikaty operatora do wyświetlenia (⑦), żadne polecenia.

## ⑤ Zapis lokalny

Od 2026-10-28 wszystkie trzy zapisy są **domyślnie wyłączone**. Włącza je `NAME=1` w środowisku
albo w `.env` obok `start-dashboard.sh`: `DRIVE_STORE_ENABLED` (baza jazd; bez niej jazdy i wyścigi
nie są zapisywane, ekran Sesje pokazuje tylko to, co już jest w bazie), `CSV_LOG_ENABLED` (log CSV
co 5 s) i `RAW_SAMPLE_LOG` (każda próbka do CSV).

**Baza jazd** (`backend/recording/drive_store.py` → `obd_logs/drives.db`, SQLite): każda wartość
z busa (`sensor/...`) i każda surowa odpowiedź auta (`obd/raw`), z czasem. Od 2026-10-07 wiersz w
`drives` to **sesja**: otwiera ją wejście w tryb Jazda/Wyścig, zamyka wyjście z trybu albo zamknięcie
aplikacji (`SessionManager` → `DriveStore.begin/end`, `trigger_topic=None`). Poza sesją nic się nie
zapisuje. (Dawny tryb — jazda otwierana przez połączenie OBD i zamykana po 120 s ciszy — działa
nadal, gdy `DriveStore` dostanie `trigger_topic`.)

| tabela | co |
|---|---|
| `drives` | jedna sesja: auto, start, koniec, `kind` (drive/race), `track_id`, `track_name` |
| `laps` | okrążenia sesji: numer, czas, sektory (JSON), ważne, koniec — wskazują zakres w `samples`, nie kopiują próbek |
| `channels` | kanały auta z rejestru (`ChannelRegistry.catalog()`) |
| `samples` | `drive_id, ts, key, value`: każda zdekodowana wartość |
| `raw_replies` | `drive_id, ts, module, request, hex`: surowe bajty, żeby nowe skalowanie przeliczyć wstecz |

Stary plik bazy (bez nowych kolumn i tabeli `laps`) uzupełnia się sam przy starcie. Ekran Sesje czyta
bazę przez `SqliteSessionRepository` (tylko odczyt). `RAW_SAMPLE_LOG=1` dodaje drugi zapis sesji:
każda próbka do `obd_logs/sesja_<data>_<rodzaj>.csv`, jeden plik na sesję.

Zapis grupowany co sekundę w jedną transakcję (tryb WAL). Po zaniku zasilania ginie najwyżej
ostatnia sekunda, a plik zostaje cały. Eksport:
```
./venv/bin/python tools/drive_export.py                 # lista jazd
./venv/bin/python tools/drive_export.py 7               # jazda 7: kolumna na kanał, 10 wierszy/s
./venv/bin/python tools/drive_export.py 7 --long        # każda wartość tak, jak przyszła
./venv/bin/python tools/drive_export.py 7 --raw         # surowe odpowiedzi auta
```

**Log CSV** (`backend/recording/local_csv_logger.py`, `CSV_LOG_ENABLED=1`): co 5 s jeden wiersz do
`obd_logs/obd_full_log.csv`. Zostaje jako prosty podgląd trendów.

## ⑥ Interfejs na zewnątrz: Kafka do Chronoracera (`backend/kafka/kafka_service.py`)

Auto jest producentem na publicznym listenerze Kafki wyścigu (kontrakt:
`chronoracer/docs/component-kafka.md`). Każda wartość z `sensor/*` dostaje znacznik czasu w chwili
publikacji na szynie, trafia do batcha swojego czujnika (okno ≤ 2 s) i co 0,5 s wychodzi jako jeden
rekord Avro `SensorBatch` na topic `data`. Klucz wiadomości to `kafka_id` kanału
(`backend/channels/definitions.py`, maks. 12 znaków ASCII). TLS i token Auth0 (client credentials)
robi sama librdkafka. Sekret klienta: z `OKTA_CLIENT_SECRET` / `secrets_local.py`, a w aucie bez
niego z Google Secret Managera, czytany kluczem konta serwisowego `chronoracer-car` (`CAR_SA_KEY`,
`backend/kafka/gcp_secret.py`). `backend/kafka/uplink.py` ponawia ten odczyt co 30 s, gdy auto
wystartowało bez sieci; dash działa bez uplinku, producent pojawia się sam po udanym odczycie.

Wysyłane są wszystkie odczyty, nie migawki: Core potrzebuje prawdziwych czasów próbek, a powtórzona
stara wartość byłaby fałszywym odczytem w bazie wyścigu. Kanały bez opisu w `definitions.py` są
pomijane. Przy braku brokera librdkafka trzyma kolejkę w pamięci (30 min), po restarcie aplikacji
przepada. Stan łącza: wiersz „Łącze z boksem” w diagnostyce i kropka `serverConnected` na dashu.

Domyślnie wyłączone; `KAFKA_ENABLED=1` włącza. Do brokera z `chronoracer/core/dev-only/dev-docker`:
`KAFKA_BOOTSTRAP=localhost:9092 KAFKA_SECURITY=plaintext`.

### Bez auta: symulator na biurku (2026-10-22)

Profil `cars/symulator.json` („Symulator (biurko)”, do wyboru na ekranie Samochód) ma jedno źródło
typu `sim` (`backend/data_sources/sim/`), które zastępuje naraz auto i RaceBoxa: publikuje wszystkie
60 kanałów czujników z `channels/definitions.py` (bez pięciu wyjść pomiaru okrążeń) jako wartości
błądzące w zakresie kanału oraz ramki GPS w stałym miejscu przez tę samą funkcję, co RaceBox
(`bus_updates`). Reszta aplikacji nie wie, że to nie auto: zegary, zapis, Kafka dostają te same
topiki. Tempo: `SIM_SENSOR_HZ` (domyślnie 6) i `SIM_GPS_HZ` (25); wyższe Hz gęściej próbkuje ten
sam stan, czyli obciąża szynę i uplink, nie zmieniając tego, co widać.

Test łącza z Kafką na laptopie w tym samym wifi (broker z `chronoracer/core/dev-only/dev-docker/kafka`):

```sh
CAR_PROFILE=symulator KAFKA_ENABLED=1 KAFKA_SECURITY=plaintext KAFKA_BOOTSTRAP=<ip-laptopa>:9092 ./venv/bin/python -u main.py
```

Broker musi ogłaszać adres osiągalny z Pi (`KAFKA_ADVERTISED_LISTENERS` z IP laptopa, nie
`localhost`), inaczej klient dostanie od brokera `localhost:9092` i połączy się sam ze sobą.
Pełny projekt symulatora (wirtualny kierowca po torze, panel w przeglądarce laptopa, awarie):
`docs/specs/2026-10-22-symulator-design.md`.

Od 2026-11-16 kanał serwer → auto istnieje, ale tylko dla flag i komunikatów operatora (⑦): do
wyświetlenia, bez poleceń i bez potwierdzeń.
Usunięte 2026-10-28, bo nie miały ani nadawcy, ani odbiorcy: lustro ekranu `event/display_state`
z zdalnym przyciskiem, `backend/controls/` z polityką local/remote, moduł „Wyścig” z timerami
wyścigu i stintu (`backend/stint/`), werdykt z historią wykresów.

## ⑦ Droga powrotna: flagi i komunikaty operatora (2026-11-16)

Operator wyścigu pokazuje kierowcy flagi i krótkie komunikaty i sam decyduje, jak długo są widoczne.
Reguły: [`specs/2026-11-16-flagi-i-komunikaty-operatora.md`](specs/2026-11-16-flagi-i-komunikaty-operatora.md).
Kontrakt rekordu: `chronoracer/docs/component-kafka.md#driver-display-records`. Rekordy wysyła panel
operatora w Telemetrii (szuflada DRIVER RADIO); bez panelu auto sprawdza się narzędziem
`tools/send_operator_message.py`.

```
Kafka `event` ─► OperatorEventConsumer (własny wątek) ─► dekoder ─► szyna: "event/operator_command"
                                                                       ▼  (kolejka, opróżniana w wątku GUI co 42 ms)
                 OperatorMessagesViewModel (`operatorMessages` w QML) ─► MessageBoard: stos i reguły
                                                                       ▼
                 frontend/dash/OperatorMessage.qml (cały ekran zegarów) + OperatorStrip.qml (pasek nad zegarami)
```

- **Odbiór** (`backend/kafka/event_consumer.py`): auto czyta topic `event` przez publiczny listener,
  tym samym logowaniem Auth0 co wysyłka, więc działa to tylko z `KAFKA_ENABLED=1`; startuje go
  `uplink.py` razem z producentem. `KAFKA_EVENTS_ENABLED=0` zostawia wysyłkę i wyłącza komunikaty.
  Jeśli czytnika nie da się zbudować, auto dalej wysyła dane.
- **Tylko nowości.** Każdy start aplikacji to osobna grupa konsumentów, która zaczyna od końca
  topicu i nie zapisuje pozycji, więc po restarcie ekran jest czysty. Komunikat czasowy, który dotarł
  później niż `OPERATOR_MESSAGE_MAX_LATE_S` (10 s), jest pomijany; komunikat „do odwołania" i zgaszenie
  są stosowane zawsze. Opóźnienie liczy się względem najszybszego rekordu do tej pory, na zegarze
  monotonicznym, bo zegar ścienny Pi po starcie bez sieci nie jest miarą.
- **Dekoder** (`backend/kafka/operator_message.py`): klucz = typ wielkimi literami albo `ALL`,
  wartość = JSON z `action`, `text`, `duration_s`. Wszystko inne na tym topicu (alerty analizy,
  zdarzenia Relay, stary tekstowy format) jest pomijane i liczone.
- **Reguły** (`backend/dash/operator_messages.py`, bez Qt i bez Kafki): `MessageBoard` trzyma aktywne
  komunikaty w kolejności przyjścia. Na całym ekranie jest najnowszy, którego kierowca nie schował,
  reszta siedzi w pasku, najstarszy po lewej. Każde zdarzenie to jeden wiersz tabeli `RULES`:
  których komunikatów dotyczy i jaką strategię (`Remove`, `Hide`) się do nich stosuje. Naraz jest
  najwyżej jeden komunikat danego typu.
- **Kierowca** niczego nie potwierdza i niczego nie usuwa. OK albo ESC w Jeździe/Wyścigu chowa
  wszystkie komunikaty do paska i odsłania zegary; alarm samego auta bierze naciśnięcie pierwszy
  (`button_takers` w `bootstrap.py`). Bez komunikatu na ekranie ESC pyta o koniec jazdy jak dotąd.
- **Ekran.** Komunikaty widać tylko w Jeździe i Wyścigu. Pasek ma 44 px i przesuwa zegary w dół
  (w Wyścigu leży pod paskiem okrążeń). Flaga to sam kolor i tekst operatora, bez nazwy flagi;
  `box`, `pace`, `msg` mają mały podpis rodzaju. Pasek alarmu auta zostaje nad komunikatem.
- To kanał tylko do wyświetlania: nic, co przyjdzie z Chronoracera, nie zmienia ustawień auta ani
  dasha, a auto niczego nie odsyła.

Podgląd ekranów bez Kafki: `tools/walk_menu.py OUT_DIR` (kroki `operator_*`). Rekord wysłany ręcznie:

```sh
./venv/bin/python tools/send_operator_message.py show yellow --text "Wypadek w zakręcie 3" --duration -1
./venv/bin/python tools/send_operator_message.py clear all
```

Starsze mechanizmy po stronie kierowcy usunięto 2026-11-24, bo nic ich nie zasilało ani nie odbierało:
pełnoekranowa flaga z potwierdzeniem (`OverlayManager.push_flag`), jej skrzynka (`inbox.py`, plik
`state/inbox.json` zostaje na urządzeniu nieczytany), migotanie po OK (`ack_flash.py`) i ekran
„Wiadomość do boksu" (`event/driver_message`). Auto niczego do boksu nie wysyła poza pomiarami;
pilnuje tego `tests/test_no_pit_wall.py`.

## Uruchamianie w aucie

- Autostart: `~/.config/labwc/autostart` → `~/dashboard_app/start-dashboard.sh` (bez flag).
  Skrypt wczytuje gitignorowany `.env` obok siebie (`CAR_SA_KEY` albo `OKTA_CLIENT_SECRET`,
  opcjonalnie `KAFKA_ENABLED=1`);
  `--kafka` / `--no-kafka` nadpisuje.
- Skrypt pilnuje jednej kopii aplikacji i po awarii uruchamia ją ponownie po ~2 s.
- Log aplikacji: `app.log` w katalogu aplikacji; każda linia z datą, czasem i literą poziomu
  (`backend/app/logsetup.py`, moduły logują przez `logging`). Przy każdym starcie log większy niż 5 MB przechodzi do
  `app.log.1` (poprzedni do `app.log.2`). Powtarzające się problemy (brak adaptera, brak GPS) są
  zapisywane raz, przy zmianie stanu.
- Restart: `./restart-dashboard.sh` (opcjonalnie `--kafka` / `--no-kafka`). Zatrzymuje skrypt
  startowy i aplikację, potem uruchamia skrypt od nowa, więc działa nowy kod, nowy `.env` i podane
  flagi. Działa też przez SSH, czeka, aż aplikacja wstanie, i wypisuje początek nowego logu.
  Samo zabicie procesu `python -u main.py` też uruchamia aplikację od nowa, ale ze starymi
  ustawieniami skryptu: zmiany w `.env` i flaga `--kafka` nie wejdą. Nie uruchamiać ręcznie
  drugiego `start-dashboard.sh` obok działającego.
- Wysyłka do Chronoracera w aucie krok po kroku, z typowymi błędami:
  [`wysylka-do-chronoracera.md`](wysylka-do-chronoracera.md).

## Profil auta i kanały

Auto wybiera kierowca w menu (Samochód; zapisane w `state/car_selection.json`, zmiana = ponowne
uruchomienie). `CAR_PROFILE` w środowisku ma pierwszeństwo, a bez obu działa `corolla_hev`
(`backend/cars/selection.py`). Plik `cars/<auto>.json` — profil — mówi,
**jakie źródła danych uruchomić** (Corolla: `toyota_poll` + `racebox`) i **jakie są limity
silnika** (RPM, temperatury, prędkość). Każde źródło ogłasza swoje kanały (`channels()`),
`backend/cars/sources.py` je uruchamia i składa listę kanałów auta. Jeden kanał = jedno
źródło; konflikt rozstrzyga `skip` w profilu albo kolejność (wpis w logu).

Kanał nazywa się tym, czym jest: `coolant_temp`, a nie `obd_coolant_temp` czy
`water_temperature`. Opis kanału (`backend/channels/definitions.py`) nie zależy od auta;
limity są w profilu. Brak limitu = brak alarmu. `ChannelRegistry` łączy opis, limity i to,
co auto naprawdę podaje — menu każdego modułu pokazuje tylko te kanały, a zapisany kanał,
którego auto nie ma, pokazuje „brak w tym aucie”.

Makiety (zaakceptowane 2026-10-06): struktura — https://claude.ai/artifact/BrVmKVy8i8nrQHHUwTS46z,
menu i układy — https://claude.ai/artifact/2kHpvUc88r9U5bJj9QoJhb.

## Struktura `backend/`

Dane płyną: `data_sources/` → `data_bus/` → odbiorcy (`recording/`, `kafka/`, `dash/`).

| Katalog | Co tam jest |
|---|---|
| `config.py` (korzeń repo) | ustawienia startowe: adresy sprzętu, włączniki (`RACEBOX_ENABLED`, `KAFKA_ENABLED`, …), dane Kafki. Czyta go tylko `main.py` |
| `backend/inputs/` | przyciski kierowcy → akcje: kontrakt (`base.py`) i źródła (`keyboard.py` w aucie, `window.py` na biurku) |
| `backend/data_sources/` | odczyt danych: OBD Corolli, CAN, TPMS, GPS RaceBox, symulator |
| `backend/data_bus/` | `telemetry_bus` roznosi wiadomości po aplikacji (w procesie, bez sieci); `state_store` pamięta ostatnią wartość każdego czujnika |
| `backend/channels/` | `definitions.py`: opis każdego kanału raz (nazwa, jednostka, grupa, skala); `registry.py`: lista kanałów tego auta z jego limitami — jedyne źródło dla zegarów, alarmów, diagnostyki i zapisu |
| `backend/cars/` + `cars/*.json` | profil auta: które źródła danych uruchomić i limity silnika; zmiany progów z ekranu w `state/car_limits.json` |
| `backend/recording/` | zapis lokalny: baza sesji (SQLite), surowy CSV sesji, log CSV trendu |
| `backend/tracks/` | tory: model (bramki a→b, linia środka), geometria, format pliku `electra-track`, repozytorium SQLite z migracją starej bazy, źródła torów (pendrive), nagrywanie toru przejazdem |
| `backend/gps/` | próbki GPS (`GpsSample`) i ich rozsyłanie (`GpsFeed`) — wspólne dla torów i pomiaru okrążeń |
| `backend/timing/` | kontrakt `LapTimer` + `GateLapTimer` (do 5 sektorów), postęp i delta, zdarzenia okrążeń na szynę |
| `backend/sessions/` | sesja (jazda/wyścig), kontrakt `SessionRecorder`, `SessionManager`, odczyt sesji dla ekranu |
| `backend/modes/` | tryby Jazda i Wyścig: cykl życia sesji i uzbrojenie pomiaru okrążeń |
| `backend/menu/` | szkielet menu bez Qt: ekran, stos ekranów, trasowanie klawiszy, ekrany ogólne; `bridge.py` = most do QML |
| `backend/screens/` | ekrany aplikacji (menu główne, tryby, tory, auto, sesje, ustawienia) + `factory.py` |
| `backend/app/` | `bootstrap.py` (start), `wiring.py` (złożenie menu), porty do zegarów, `TimingBridge`, status menu, restart, logowanie, sonda Wi-Fi |
| `backend/viewmodels/` | obiekty dla QML: `dash` (sloty, układy, profile), `alerts`, `gps`, `connectivity`, `operatorMessages` (flagi i komunikaty operatora) |
| `backend/kafka/` | producent do Chronoracera: każdy odczyt z `sensor/*` ze znacznikiem czasu, batch per czujnik (okno ≤ 2 s) jako Avro `SensorBatch` na topic `data` publicznej Kafki (TLS + token Auth0, oba robi librdkafka). Klucz wiadomości = `kafka_id` kanału z `channels/definitions.py`. Włącznik `KAFKA_ENABLED`, kontrakt: `chronoracer/docs/component-kafka.md`. W drugą stronę `event_consumer.py`: czytnik topicu `event` (flagi i komunikaty operatora, `operator_message.py` dekoduje rekord) → `event/operator_command` na szynie; włącznik `KAFKA_EVENTS_ENABLED`. Oba startuje `uplink.py` |
| `backend/relay/` | start wyścigu na Chronoracerze z auta: klient Relay (`POST /race/start`, `GET /race/status`) z tokenem Auth0 tej samej aplikacji co Kafka, ID wyścigu i kierowcy (`ids.py`), stan i zapytania poza wątkiem GUI (`server_race.py`). Ekran: Ustawienia › Serwer wyścigu (`backend/screens/server_race.py`). Adres: `RELAY_URL`, kontrakt: `chronoracer/docs/component-relay.md` |
| `backend/dash/` | to, co widzi kierowca: alarmy czujników (`sensor_alarms.py`), moduły slotów i reguły ich menu (`module_menu.py`), profile kierowców, czcionki, tryb nocny, flagi i komunikaty operatora (`operator_messages.py`: stos i reguły) |

Importy zawsze z prefiksem: `from backend.data_bus.telemetry_bus import TelemetryBus`.
Pilnuje tego `tests/test_import_layout.py`.

## Pliki, od których warto zacząć

| plik | co |
|---|---|
| `main.py` → `backend/app/bootstrap.py` | start aplikacji: serwisy, view modele, okno |
| `backend/viewmodels/dash.py` | most Python ↔ QML zegarów: sloty, układy, profile |
| `backend/app/wiring.py`, `backend/screens/factory.py` | złożenie menu, trybów, torów i sesji; który ekran z czym |
| `frontend/menu/MenuView.qml`, `frontend/DashWindow.qml` | strony menu i okno (menu albo zegary) |
| `config.py` | ustawienia: `CAR_PROFILE`, porty, Kafka |
| `backend/data_sources/toyota_poll_service.py` | odczyt Corolli |
| `backend/kafka/event_consumer.py`, `backend/dash/operator_messages.py`, `frontend/dash/OperatorMessage.qml`, `OperatorStrip.qml` | flagi i komunikaty operatora: odbiór z Kafki, reguły, rysowanie |
| `backend/channels/definitions.py`, `registry.py`, `cars/*.json` | opisy kanałów, lista kanałów auta, profile aut i limity |
| `backend/dash/modules.py` | numery modułów ekranu → pliki QML |
| `state/driver_profiles.json` | profile kierowców i układy ekranu |
| `frontend/dash/DashView.qml`, `GaugeSlot.qml`, `modules/ModuleBase.qml`, `modules/*.qml` | ekran |
| `obd_logs/corolla_2026-10-03/README.md` | co i jak rozkodowaliśmy w Corolli |
