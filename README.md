# Electra Racing Dashboard

The onboard app of the Chrono Racer team. It runs on a Raspberry Pi in the car, on a 1280×400 panel, and:

- shows the driver gauges built from car data (OBD, RaceBox GPS, tire pressure) and sensor alarms,
- measures laps and sectors from GPS on a track recorded with the car,
- sends readings to Chronoracer through Kafka,
- displays the flags and messages that the race operator sends to the driver,
- lets the driver start a race on the server.

Without the car it runs on a laptop with a data simulator.

## Quick start

Python 3.12 is required.

```sh
python3 -m venv venv && venv/bin/pip install -r requirements.txt

CAR_PROFILE=symulator INPUTS=window DASH_WINDOWED=1 ./venv/bin/python main.py   # laptop: 1280×400 window
CAR_PROFILE=symulator INPUTS=window ./venv/bin/python main.py                   # laptop: full screen, exit with Ctrl+C
./start-dashboard.sh                                                            # car: startup loop from autostart
```

Keys: arrows, Enter (OK), Esc (back), Tab (Menu). In the main menu, Enter on the "Jazda" (drive) tile
opens the gauges.

## Launch options

`main.py` has no flags of its own. It is set up with environment variables written before the command,
as in the quick start (`NAME=value NAME=value ./venv/bin/python main.py`). A yes/no option is on only with
the value `1`. A variable replaces the default from `config.py` until the app is started without it.
`start-dashboard.sh` also reads them from the gitignored `.env` next to it.

In the car, six of them are also set in the app: Ustawienia › Opcje aplikacji (marked "menu" below). The
choice is saved in `state/app_options.json` and holds from the next start. A variable set in the
environment or in `.env` still wins over it, and the menu then shows the option greyed out.

**Car and data**

| Variable | Default | What it does |
|---|---|---|
| `CAR_PROFILE` | `corolla_hev` | which car the app runs as: `corolla_hev`, `mx5_nc` or `symulator` (desk simulator in place of the car and the GPS). Set, it wins over the car chosen on the Samochód screen, and the menu cannot change it |
| `OBD_PORT` | empty | port of the OBD adapter; empty: any vLinker found under `/dev/serial/by-id` |
| `RACEBOX_ENABLED` (menu) | `1` | `0` turns off the RaceBox GPS |
| `RACEBOX_ADDRESS` | the team's RaceBox | Bluetooth address of the RaceBox; empty: look for any device named RaceBox… |
| `CAR_LIMITS_PATH` | `car_limits.json` | file with the driver's alarm threshold changes, in `STATE_DIR` |
| `STATE_DIR` | `state` | folder of what the app saves while running: driver profiles and their layouts, car choice, thresholds, night mode |

**Screen and keys**

| Variable | Default | What it does |
|---|---|---|
| `DASH_WINDOWED` | `0` | `1`: an ordinary 1280×400 window with a title bar instead of the whole screen (desk) |
| `INPUTS` | `keyboard` | where the keys come from: `keyboard` (the car's USB keyboards, Linux only), `window` (keys pressed in the app's window, desk); several separated by commas |

**Saving data in the car.** Drives, races and their laps are always saved, to `DRIVE_DB_PATH`.

| Variable | Default | What it does |
|---|---|---|
| `DRIVE_STORE_ENABLED` (menu) | `0` | `1`: also every sensor value and raw car reply of a drive or race, into the same file; then Sesje › "Dodaj pliki CSV" has sensor data to write |
| `DRIVE_DB_PATH` | `obd_logs/drives.db` | the database of sessions and laps; the CSV files from Sesje go next to it |

**Simulator** (`CAR_PROFILE=symulator`)

| Variable | Default | What it does |
|---|---|---|
| `SIM_SENSOR_HZ` | `6` | how many times a second the simulated channels change (1–2000) |
| `SIM_GPS_HZ` | `25` | how many GPS positions a second (1–2000); the car drives a 30 m circle once a minute either way |

**Chronoracer** (details: [`docs/chronoracer.md`](docs/chronoracer.md))

| Variable | Default | What it does |
|---|---|---|
| `KAFKA_ENABLED` (menu) | `0` | `1`: send every reading to the race server, and show the operator's flags and messages |
| `KAFKA_BOOTSTRAP` | `ingest.chronoracer.live:9094` | address of the race Kafka; a local broker: `localhost:9092` |
| `KAFKA_SECURITY` | `sasl_ssl` | `sasl_ssl` (the race server, with login) or `plaintext` (a local broker without login) |
| `KAFKA_CLIENT_ID` | `electra-car-95` | the car's name for Kafka |
| `KAFKA_FLUSH_INTERVAL` (menu) | `0.5` | seconds between sends |
| `KAFKA_EVENTS_ENABLED` (menu) | `1` | `0`: keep sending, but do not read the operator's flags and messages |
| `OPERATOR_MESSAGE_MAX_LATE_S` (menu) | `10` | a timed operator message that arrives later than this many seconds is not shown |
| `OKTA_CLIENT_SECRET` | empty | the login secret for Kafka and Relay |
| `CAR_SA_KEY` | empty | path to the car's Google key; without `OKTA_CLIENT_SECRET` the app reads the secret with it |
| `RELAY_URL` | `https://relay.chronoracer.live` | address used by Ustawienia › Serwer wyścigu to start the race on the server |

**Launcher scripts in the car**

| Command | What it does |
|---|---|
| `./start-dashboard.sh` | reads `.env`, starts the app and starts it again whenever it exits; `KAFKA_ENABLED` from `.env`, else the menu's choice |
| `./start-dashboard.sh --kafka` / `--no-kafka` | the same, with sending to Chronoracer on / off, whatever `.env` says |
| `./restart-dashboard.sh` (also with `--kafka` / `--no-kafka`) | stops the app and its loop, then runs `start-dashboard.sh` again, so a changed `.env` takes effect |

Every setting, including the ones changed only in `config.py`:
[`docs/configuration.md`](docs/configuration.md).

## Documentation

| document | what it contains |
|---|---|
| [`docs/usage.md`](docs/usage.md) | starting the app, keys, menu and screens, gauges, alarms, tracks, operator flags |
| [`docs/how-it-works.md`](docs/how-it-works.md) | the short version in pictures: from the car to the gauge, the bus, channels, modes and sessions |
| [`docs/architecture.md`](docs/architecture.md) | how the app works inside: data flow, packages, tracks, lap timing, tests and tools |
| [`docs/car-data.md`](docs/car-data.md) | data sources, channels, car profiles and limits |
| [`docs/chronoracer.md`](docs/chronoracer.md) | Kafka, operator flags, starting the race through Relay, Auth0 secret, checking the connection |
| [`docs/configuration.md`](docs/configuration.md) | every setting from `config.py`, launcher scripts, files kept out of git |

## Tests and lint

```sh
./venv/bin/python -m pytest      # from the repository root
./venv/bin/ruff check .
```

Tests are laid out like the code: `tests/<package>/` for `backend/<package>/`, plus `tests/config/` for
`config.py` and `tests/tools/` for `tools/`. More, including mutation tests:
[`docs/architecture.md`](docs/architecture.md#tests-and-tools).

## Repository layout

| directory | what |
|---|---|
| `backend/` | Python: data sources, bus, lap timing, tracks, menu and screens, Kafka, Relay |
| `frontend/` | QML: window, gauges (`dash/`), menu (`menu/`) |
| `cars/` | car profiles (in git) |
| `tests/`, `tools/` | tests and tools: screen preview, OBD probing |
| `scripts/` | Pi scripts: SIM7600 modem, panel EDID |
| `assets/` | fonts and graphics |
| `state/`, `tracks/`, `obd_logs/` | what the app and the measurement tools save while running (outside git) |
