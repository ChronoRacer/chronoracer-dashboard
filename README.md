# Electra Racing Dashboard

Aplikacja pokładowa zespołu Chrono Racer: zegary dla kierowcy na panelu 1280×400 w aucie
(Raspberry Pi), zapis każdej wartości z auta do lokalnej bazy, pomiar okrążeń z GPS
(RaceBox), wysyłka odczytów do Chronoracera przez Kafkę i wyświetlanie flag oraz komunikatów,
które operator wyścigu wysyła kierowcy.

Pełny opis: [`docs/architektura-pokladowa.md`](docs/architektura-pokladowa.md). Specyfikacje
funkcji z datami: [`docs/specs/`](docs/specs/).

## Uruchomienie

```sh
python3 -m venv venv && venv/bin/pip install -r requirements.txt
./venv/bin/python main.py                                  # auto z state/car_selection.json (domyślnie Corolla)
CAR_PROFILE=symulator ./venv/bin/python main.py            # bez auta: symulator na biurku
CAR_PROFILE=symulator KAFKA_ENABLED=1 KAFKA_SECURITY=plaintext KAFKA_BOOTSTRAP=localhost:9092 ./venv/bin/python main.py
CAR_PROFILE=symulator INPUTS=window DASH_WINDOWED=1 ./venv/bin/python main.py   # na laptopie: okno i klawisze z okna
```

Na laptopie nie ma panelu ani klawiatur z `/dev/input`, więc `DASH_WINDOWED=1` otwiera dash jako zwykłe
okno 1280×400 zamiast pełnego ekranu, a `INPUTS=window` bierze klawisze z tego okna (te same co w aucie:
strzałki, Enter = OK, Esc = Cancel, Tab = Menu). W aucie oba są wyłączone.

Ustawienia sprzętu i włączniki: `config.py` (nadpisywane zmiennymi środowiska). W aucie
aplikację uruchamia `start-dashboard.sh` z autostartu labwc; log w `app.log`. Wysyłka do Chronoracera:
`./start-dashboard.sh --kafka` (albo `KAFKA_ENABLED=1` w gitignorowanym `.env` obok skryptu); `--no-kafka`
wyłącza. Sekret Auth0 do Kafki: w `.env` `CAR_SA_KEY=/ścieżka/car-sa.json` (klucz konta serwisowego
`chronoracer-car`, aplikacja sama czyta nim sekret z Secret Managera przy starcie, ponawia gdy nie ma
sieci) albo wprost `OKTA_CLIENT_SECRET=...` (laptop). Krok po kroku, z typowymi błędami:
[`docs/wysylka-do-chronoracera.md`](docs/wysylka-do-chronoracera.md).
Z włączoną wysyłką dash pokazuje też flagi i komunikaty operatora (temat `event`): najnowszy na całym
ekranie zegarów, starsze w pasku u góry; OK albo ESC chowa je do paska. `KAFKA_EVENTS_ENABLED=0` w `.env`
wyłącza same komunikaty; rekord wysłany ręcznie: `tools/send_operator_message.py`.
Restart całości (pętla startowa + aplikacja, z nowym `.env` i kodem): `./restart-dashboard.sh`
(działa też przez SSH; flagi jak w `start-dashboard.sh`). Zapis lokalny (`drives.db`, `obd_full_log.csv`,
`sesja_*.csv`) jest domyślnie wyłączony; włącza go w `.env` `DRIVE_STORE_ENABLED=1`, `CSV_LOG_ENABLED=1`,
`RAW_SAMPLE_LOG=1`.

## Testy i lint

```sh
./venv/bin/python -m pytest      # z korzenia repo; katalog tests/
./venv/bin/ruff check .
```

Testy leżą tak jak kod: `tests/<pakiet>/` dla `backend/<pakiet>/` (do tego `tests/config/` dla `config.py`
i `tests/tools/` dla `tools/`). Bezpośrednio w `tests/` są tylko dwa testy pilnujące całego repo:
`test_import_layout.py` i `test_no_pit_wall.py`.

Podgląd ekranów bez auta: `./venv/bin/python tools/walk_menu.py OUT_DIR`.

Testy mutacyjne (czy testy zauważą zmianę w kodzie `backend/`; ustawienia w `setup.cfg`, kopia robocza
w gitignorowanym `mutants/`):

```sh
./venv/bin/mutmut run                               # całość trwa około godziny; przerwany przebieg wznawia się
./venv/bin/mutmut run "backend.timing.gate_timer*"  # jeden moduł
./venv/bin/mutmut results                           # mutanty, których żaden test nie złapał
./venv/bin/mutmut show <nazwa mutanta>              # co dokładnie zostało zmienione
```

Na macOS przed `mutmut run` trzeba ustawić `OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES`, inaczej procesy
potomne z Qt kończą się błędem.

## Struktura

| katalog | co |
|---|---|
| `backend/` | Python: źródła danych → szyna → zegary, zapis, Kafka; menu i ekrany bez Qt |
| `frontend/` | QML: okno, zegary (`dash/`), menu (`menu/`) |
| `cars/`, `config/` | profile aut i polityka sterowania (w git) |
| `state/`, `obd_logs/`, `tracks/` | to, co aplikacja zapisuje w trakcie pracy (poza git) |
| `tools/`, `scripts/` | narzędzia: eksport jazd, sondowanie OBD, render ekranów |
