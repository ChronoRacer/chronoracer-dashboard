# Electra Racing Dashboard

The onboard app of the Chrono Racer team. It runs on a Raspberry Pi in the car, on a 1280×400 panel, and:

- shows the driver gauges built from car data (OBD, RaceBox GPS, tire pressure) and sensor alarms,
- measures laps and sectors from GPS on a track recorded with the car or imported from a USB stick,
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
