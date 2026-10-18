# Aplikacja pokładowa: jak działa od auta do ekranu

Stan na 2026-10-04, branch `feature/corolla-obd`, auto: Toyota Corolla 2.0 hybrid (2023);
menu główne, tryby, tory i sesje: 2026-10-07, gałąź `feature/menu-glowne` (sekcja „Menu główne,
tryby i sesje”). Dokument opisuje tylko część pokładową (`dashboard_app`) i to, co wystawia na
zewnątrz.

## Mapa

```
auto (moduły ABS / silnik / hybryda)
  │ CAN 500 kbps ↔ vLinker FS (ELM327 + chip USB FTDI) ↔ USB ↔ Raspberry Pi
  ▼
① ToyotaPollService   pyta po kolei, dekoduje bajty na liczby           ~6 Hz na kanał
② TelemetryBus        ogłasza "sensor/<klucz>" = wartość (i "obd/raw" = surowe bajty)
③ StateStore          ostatnia wartość + czas jej przyjścia, w RAM
  ├─ ④ ekran (QML)    czyta co 42-50 ms
  ├─ ⑤ zapis lokalny  każda wartość → obd_logs/drives.db (+ CSV co 5 s)
  ├─ ⑥ MQTT           co 0,25 s → broker (w Corolli teraz wyłączone)
  └─ ⑦ Kafka          każdy odczyt, batch co 0,5 s → Chronoracer (KAFKA_ENABLED=1)
```

Każdy etap ma własne tempo. Każdy czytelnik widzi najwyżej tyle, ile przyszło z auta, i najwyżej
tyle, ile sam czyta. Ekran odświeża się 24 razy na sekundę, ale nowa liczba pojawia się tylko tyle
razy, ile razy zapytano auto. Serwer dostaje 4 migawki na sekundę niezależnie od tempa odpytywania.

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
SLOW = [   # w każdym cyklu JEDNA pozycja, po kolei (18 pozycji: temperatury, bateria, paliwo, ...)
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

Python wystawia ekranowi obiekt `dashboard` (`main.py`, klasa `Dashboard`):
```python
engine.rootContext().setContextProperty("dashboard", dashboard)
```
QML woła np. `dashboard.sensorValuesByKey()` i dostaje słownik ze StateStore. Wartości starsze
niż 30 s nie są zwracane, więc ekran pokazuje wtedy „—”.

Budowa ekranu:
```
DashWindow.qml        okno na HDMI-A-1, 1280×400
 ├─ DashContent.qml   zegary: 3 sekcje + alarmy i flagi — widoczne w trybie Jazda/Wyścig
 │   ├─ loaderLeft    ──► np. single_gauge.qml  (okrągły zegar)       i w edycji układu
 │   ├─ loaderMiddle  ──► np. four_gauges.qml   (4 kafle)
 │   └─ loaderRight   ──► np. map_slot.qml      (mapa GPS)
 ├─ RaceStrip.qml     pasek okrążeń nad zegarami (tylko Wyścig; zegary dostają 348 px)
 └─ ShellView.qml     menu główne i jego strony, dialogi, komunikaty (frontend/shell/)
```
Kontekst QML: `dashboard` (zegary), `admin` (czasy wyścigu z pit-wallu), `shell` (stan menu,
`backend/shell/bridge.py`), `timing` (pasek okrążeń, `backend/app/timing_bridge.py`).
`Loader` działa jak `<iframe>` z podmienianym `src`. Kafel co 50 ms pobiera słownik
(`Timer` w `four_gauges.qml`), a napis jest z nim powiązany.

W repo jest też **nowy interfejs „konsola”** (`frontend/console/`): 5 widoków (Przegląd, Boks, Stint,
Zjazd, Diagnostyka), 7 modułów ze stylami, menu modułu w trzech krokach. Jest prawie skończony,
ale okno nie jest na niego przełączone. Projektowano go pod MX-5 (moduł opon, progi).
Stary moduł sześciu kanałów (`six_data.qml`) wybiera kanały po numerze z listy czujników
analogowych, więc nie pokaże kanałów OBD. Nowy `Szesc.qml` czyta po nazwie.

## Menu główne, tryby i sesje (2026-10-07)

Projekt: `docs/superpowers/specs/2026-10-07-menu-glowne-design.md` (wymagania kierowcy:
`docs/koncepcja-menu-glownego.md`).

Aplikacja startuje na **menu głównym** (Jazda, Wyścig, Tory, Samochód, Sesje, Ustawienia). Nic nie
startuje samo: żaden tryb, żaden zapis sesji, pomiar okrążeń rozbrojony. Źródła danych auta
(OBD, RaceBox) łączą się od razu — to nie tryb.

```
klawiatura ─► InputSource ─► akcje ("Up", "OK", "text:a", "config:+1")      pit-wall ─► przycisk ─┐
                                 ▼  (wątek GUI)                                                   │
                     ShellBridge ─► Navigator ─► route() ─► ekran na wierzchu ◄───────────────────┘
                                    stos ekranów (Python)      │ zależy tylko od kontraktów:
                                                               ├─ Mode (DriveMode / RaceMode)
                                                               │    ├─ SessionManager ─► SessionRecorder[]: DriveStore, RawSampleRecorder
                                                               │    └─ LapTimer: GateLapTimer ◄─ GpsFeed ◄─ RaceBox event/gps_sample
                                                               ├─ TrackRepository (SQLite) ◄─ TrackSource (pendrive) / TrackRecorder
                                                               └─ porty do zegarów: DashPort, profile, układy, progi, wiadomości
```

- **Ekrany w Pythonie** (`backend/shell/` szkielet, `backend/screens/` ekrany aplikacji): każdy
  ekran ma stan i obsługę klawiszy, a QML (`frontend/shell/`) rysuje tylko słownik `view()`. Testy bez Qt;
  ten sam stan idzie do lustra pit-wallu (`display_state.ui.shell`).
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
- **Auto** wybiera się tylko z menu (`car_selection.json`); zmiana = ponowne uruchomienie procesu.
  `CAR_PROFILE` w środowisku ma pierwszeństwo.
- Złożenie wszystkiego: `backend/app/wiring.py` (`build_shell`), wołane z `main()`.

Podgląd wszystkich ekranów bez auta: `tools/walk_shell.py OUT_DIR` (prawdziwe ekrany i zegary,
symulowane okrążenia GPS, dane demo) albo `tools/render_shell.py STAN.json OUT.png`
(stany przykładowe w `docs/design/shell-scenarios/`).

## Profile kierowców: `driver_profiles.json` + `backend/dash/driver_manager.py`

```
profil kierowcy ("Corolla", ...)
 └─ konfiguracje, max 5 ("Jazda", "Silnik", "Dynamika")    ← klawisze 7/9, 1-5
     └─ 3 sloty: {"module": 1-7, "config": {kanały, styl}}
```
Numery modułów rozwiązuje `backend/dash/modules.py` (np. 1 = Nadzór → `single_gauge.qml`,
4 = Cztery kanały → `four_gauges.qml`). `Dashboard._apply_profile()` wstawia właściwy plik do
każdego loadera, a moduł czyta swoją listę kanałów z `dashboard.slotConfigs[nr_slotu]`.
Zmiany z menu zapisują się z powrotem do pliku.

Plik ma `"version": 3`. Starsze wersje aplikacja migruje sama przy starcie, z kopią obok
(`driver_profiles.json.pre-v2` / `.pre-v3`): v2 → v3 zmienia nazwy kanałów na nowe.

Opis kanału (nazwa, jednostka, zakres) pochodzi z `backend/channels/definitions.py`, a progi
ostrzeżenia i alarmu z profilu auta (`cars/<auto>.json` + `car_limits.json`); łączy je
`backend/channels/registry.py` (sekcja „Profil auta i kanały”).

## Sterowanie: `backend/inputs/` (`base.py` + `keyboard.py`)

Każde źródło sterowania (dziś klawiatura USB, w przyszłości np. przyciski Zigbee albo na kierownicy)
implementuje ten sam kontrakt `InputSource`: `start()`, `stop()` i wysyła akcje z jednego słownika:
`Up`, `Down`, `Left`, `Right`, `OK`, `Cancel`, `Menu`, `config:+1`, `config:-1`, `config:<n>`, a od
2026-10-07 także **akcje tekstowe** `text:<znak>`, `text:space`, `text:backspace`. Akcje trafiają do
ekranu na wierzchu menu (`ShellBridge.input`), nie wprost do zegarów; ekran nie wie, skąd przyszły.
Litery dostaje tylko ekran z aktywnym polem tekstowym; gdzie indziej litery nic nie robią,
Backspace działa jak ESC, a cyfry 1–8 wybierają układ (`backend/shell/router.py`). Akcje spoza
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

## Ustawienia i akcje: `backend/controls/controls.py`

Każde ustawienie i każda akcja, którą auto przyjmuje (widok, tryb nocny, układ ekranu, profil
kierowcy, flagi i wiadomości, czasy wyścigu i stintu, cele dla kierowcy…), jest zadeklarowana raz,
w tabeli `CONTROLS`: nazwa, aliasy, sprawdzenie wartości, dokąd ją dostarczyć, opis dla menu.

Wszystko wchodzi jednym punktem, bez względu na źródło:
```python
controls.apply("layout", "+1", source="local")    # klawiatura w aucie
controls.apply("layout", "+1", source="remote")   # komenda MQTT z pit-wallu
```
`apply` rozpoznaje nazwę, sprawdza politykę dla źródła (`controls_policy.json`), sprawdza wartość,
dostarcza ją (zdarzenie na busie albo komunikat na ekranie) i ogłasza zmianę (`control/applied`,
które serwis MQTT odsyła na zewnątrz). Nigdy nie rzuca wyjątku: zwraca wynik z powodem
(`ok`, `unknown`, `invalid`, `not_allowed`, `busy`, `rate_limited`, `error`), który trafia do
potwierdzenia.

Zabezpieczenia:
- komendy zdalne: najwyżej 20 na sekundę, liczone zegarem monotonicznym (cofnięcie zegara systemowego
  niczego nie blokuje); flagi, zjazd i wiadomości nigdy nie są ograniczane;
- zmiany ciężkie dla ekranu (układ, profil, zapis układu, tryb nocny, widok) wymagają odstępu między
  komendami zdalnymi; zmiany z samego auta nie są ograniczane;
- **strażnicy** u odbiorcy odrzucają od razu to, czego ekran nie przyjmie (np. zmiana układu przy
  otwartym menu → `busy`, nieistniejący układ albo profil → `invalid`);
- układ jest zgłaszany na zewnątrz dopiero po faktycznej zmianie, z numerem pokazanego układu;
- informacje okresowe z pit-wallu (czas wyścigu, pozycja, czasy okrążeń) nie trafiają do logu ani
  z powrotem na zewnątrz.

**Polityka** (`controls_policy.json`) mówi, kto może zmieniać co: `local` (auto) i `remote`
(pit-wall), `true`/`false`. Brak pliku albo wpisu oznacza „wolno z obu stron”. Zmiana polityki nie
wymaga programowania.

**Nowe ustawienie** = jeden wpis w `CONTROLS` (i jego obsługa u odbiorcy zdarzenia).

## ⑤ Zapis lokalny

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

**Log CSV** (`backend/recording/local_csv_logger.py`): nadal co 5 s jeden wiersz do
`obd_logs/obd_full_log.csv`. Zostaje jako prosty podgląd trendów.

## ⑥ Interfejs na zewnątrz: MQTT (`backend/mqtt/mqtt_service.py`)

Auto łączy się z brokerem MQTT, który działa jak poczta z tematami. Kontrakt ze wszystkimi polami:
`docs/SERVER_INSTRUCTIONS.md`.

| temat | kierunek | co |
|---|---|---|
| `electra/racing/car-95/telemetry` | auto → | migawka kanałów co 0,25 s, tylko gdy jest `sessionId` |
| `electra/racing/car-95/comm` | auto → | status co 10 s, definicje kanałów po połączeniu, wiadomości kierowcy, ack |
| `electra/racing/car-95/command` | → auto | komendy `{"type", "body", "id"}` |

Komendy: `flag`, `box_now`, `message`, `position`, `race_time`, `target_lap`, `best_lap`, `gap`,
`stint_*`, `profile`, `button`, a dla konsoli `view`, `tire_targets`, `fuel_per_lap`, `pit_target`,
`night`. Ack znaczy „dotarło”. Efekt potwierdza lustro ekranu w telemetrii (`display_*`).

Bez połączenia telemetria trafia do `mqtt_outbox.db` (max 5000 wiadomości) i jest dosyłana później.
Rozłączenie zgłasza broker (LWT `offline`).

Słabe punkty: klucz auta `car-95` i adres brokera na sztywno; brak TLS; większość kanałów w worku
`extra` bez schematu; serwer dostaje 4 migawki na sekundę zamiast pełnych danych; `backend/api.py`
to martwy szkic (usunięty 2026-10-05). MQTT jest domyślnie wyłączone; `MQTT_ENABLED=1` je włącza.

## Uruchamianie w aucie

- Autostart: `~/.config/labwc/autostart` → `~/dashboard_app_corolla/start-dashboard.sh`.
- Skrypt pilnuje jednej kopii aplikacji i restartuje ją po awarii. Restart = zabić proces aplikacji
  (`python -u main.py`), a skrypt uruchomi go ponownie po ~2 s.
- Log aplikacji: `app.log` w katalogu aplikacji. Przy każdym starcie log większy niż 5 MB przechodzi do
  `app.log.1` (poprzedni do `app.log.2`). Powtarzające się problemy (brak adaptera, brak GPS) są
  zapisywane raz, przy zmianie stanu.
- Restart aplikacji: zabić proces `python -u main.py`, a skrypt startowy uruchomi ją ponownie.
  Nie uruchamiać drugiego skryptu, dopóki stara aplikacja się nie zamknęła.

## Profil auta i kanały

Auto wybiera kierowca w menu (Samochód; zapisane w `car_selection.json`, zmiana = ponowne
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

Obrazki: `docs/design/struktura-aut.html`, `docs/design/kanaly-corolli.html`.

## Struktura `backend/`

Dane płyną: `data_sources/` → `data_bus/` → odbiorcy (`recording/`, `mqtt/`, `race/`, `dash/`).

| Katalog | Co tam jest |
|---|---|
| `config.py` (korzeń repo) | ustawienia startowe: adresy sprzętu, włączniki (`RACEBOX_ENABLED`, `MQTT_ENABLED`, …), dane MQTT. Czyta go tylko `main.py` |
| `backend/inputs/` | przyciski kierowcy → akcje: kontrakt (`base.py`) i źródła (`keyboard.py`) |
| `backend/controls/` | co akcje robią: menu i nawigacja (`commands.py`), ustawienia z uprawnieniami local/remote (`controls.py`) |
| `backend/data_sources/` | odczyt danych: OBD Corolli, CAN, TPMS, GPS RaceBox, replay |
| `backend/data_bus/` | `telemetry_bus` roznosi wiadomości po aplikacji (w procesie, bez sieci); `state_store` pamięta ostatnią wartość każdego czujnika |
| `backend/channels/` | `definitions.py`: opis każdego kanału raz (nazwa, jednostka, grupa, skala); `registry.py`: lista kanałów tego auta z jego limitami — jedyne źródło dla zegarów, alarmów, werdyktu, diagnostyki, zapisu i MQTT |
| `backend/cars/` + `cars/*.json` | profil auta: które źródła danych uruchomić i limity silnika; zmiany progów z ekranu lub zdalnie w `car_limits.json` |
| `backend/recording/` | zapis lokalny: baza sesji (SQLite), surowy CSV sesji, log CSV trendu |
| `backend/tracks/` | tory: model (bramki a→b, linia środka), geometria, format pliku `electra-track`, repozytorium SQLite z migracją starej bazy, źródła torów (pendrive), nagrywanie toru przejazdem |
| `backend/timing/` | próbki GPS (`GpsFeed`), kontrakt `LapTimer` + `GateLapTimer` (do 5 sektorów), postęp i delta, zdarzenia okrążeń na szynę |
| `backend/sessions/` | sesja (jazda/wyścig), kontrakt `SessionRecorder`, `SessionManager`, odczyt sesji dla ekranu |
| `backend/modes/` | tryby Jazda i Wyścig: cykl życia sesji i uzbrojenie pomiaru okrążeń |
| `backend/shell/` | szkielet menu bez Qt: ekran, stos ekranów, trasowanie klawiszy, ekrany ogólne; `bridge.py` = most do QML |
| `backend/screens/` | ekrany aplikacji (menu główne, tryby, tory, auto, sesje, ustawienia) + `factory.py` |
| `backend/app/` | porty do istniejącego `Dashboard`, `TimingBridge`, status menu, restart, `wiring.py` (złożenie) |
| `backend/mqtt/` | łączność z pit-wallem przez broker MQTT + kolejka niewysłanych danych. To jeden z odbiorców `data_bus`, nie sama szyna |
| `backend/kafka/` | producent do Chronoracera: każdy odczyt z `sensor/*` ze znacznikiem czasu, batch per czujnik (okno ≤ 2 s) jako Avro `SensorBatch` na topic `data` publicznej Kafki (TLS + token Auth0, oba robi librdkafka). Klucz wiadomości = `kafka_id` kanału z `channels/definitions.py`. Włącznik `KAFKA_ENABLED`, kontrakt: `chronoracer/docs/component-kafka.md` |
| `backend/race/` | timery wyścigu i stintu (pit-wall), statystyki stintu, wykrywanie postoju |
| `backend/dash/` | to, co widzi kierowca: verdict, overlaye, inbox, moduły slotów, wykresy, profile kierowców, diagnostyka, czcionki, tryb nocny |

Importy zawsze z prefiksem: `from backend.data_bus.telemetry_bus import TelemetryBus`.
Pilnuje tego `tests/test_import_layout.py`.

## Pliki, od których warto zacząć

| plik | co |
|---|---|
| `main.py` | start aplikacji, klasa `Dashboard` (most Python ↔ QML zegarów), uruchomienie serwisów |
| `backend/app/wiring.py`, `backend/screens/factory.py` | złożenie menu, trybów, torów i sesji; który ekran z czym |
| `frontend/shell/ShellView.qml`, `frontend/DashWindow.qml` | strony menu i okno (menu albo zegary) |
| `config.py` | ustawienia: `CAR_PROFILE`, porty, MQTT |
| `backend/data_sources/toyota_poll_service.py` | odczyt Corolli |
| `backend/channels/definitions.py`, `registry.py`, `cars/*.json` | opisy kanałów, lista kanałów auta, profile aut i limity |
| `backend/dash/modules.py` | numery modułów ekranu → pliki QML |
| `driver_profiles.json` | profile kierowców i układy ekranu |
| `frontend/DashContent.qml`, `frontend/four_gauges.qml`, `frontend/single_gauge.qml` | ekran |
| `obd_logs/corolla_2026-10-03/README.md` | co i jak rozkodowaliśmy w Corolli |
