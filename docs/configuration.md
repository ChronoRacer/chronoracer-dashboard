# Configuration and launcher scripts

All the app's settings, the scripts used to start it, and the files that must not
go into git. The connection to Chronoracer is described in [`chronoracer.md`](chronoracer.md),
starting and using the app in [`usage.md`](usage.md).

## How the app is configured

- Settings are upper-case names at module level in `config.py`. `bootstrap.py`
  collects them all (`dir(config)`) and passes them to the data sources, lap timers and menu.
- Most read an environment variable with the same name. The variable replaces the default value from
  `config.py`, and a change takes effect after the app restarts. The other settings are constants in the file;
  they are changed by editing `config.py`.
- Six launch options are also set in the app, Ustawienia › Opcje aplikacji: `DRIVE_STORE_ENABLED`,
  `KAFKA_ENABLED`, `KAFKA_EVENTS_ENABLED`, `RACEBOX_ENABLED`, `KAFKA_FLUSH_INTERVAL`,
  `OPERATOR_MESSAGE_MAX_LATE_S` (`backend/app/options.py`). The choice goes to `STATE_DIR/APP_OPTIONS_PATH`
  (`state/app_options.json`, text values, e.g. `{"KAFKA_ENABLED": "1"}`), and `config.py` reads it at every
  start. For these six an environment variable wins over the saved value, which wins over the default; a
  saved value that is not a number where one is needed is ignored.
- Yes/no flags: exactly the value `1` is on, any other (also `true`) means off.
  Numbers (`SIM_SENSOR_HZ`, `KAFKA_FLUSH_INTERVAL`, `OPERATOR_MESSAGE_MAX_LATE_S`) are read
  when `config.py` is imported; a non-numeric value in the environment aborts the app start.
- `.env` is read by the `start-dashboard.sh` script, not by `main.py`. Started directly,
  `./venv/bin/python main.py` gets only the variables from the shell environment. Details in
  [Launcher scripts](#launcher-scripts).
- The device state (what the app saves while running) lives in `state/`, outside git:
  `driver_profiles.json`, `car_limits.json`, `car_selection.json`, `ui_settings.json`, `app_options.json`.
  Files from `STATE_FILES` (`backend/app/state_dir.py`) lying loose in the repository root the app
  moves to `state/` at startup, without overwriting existing ones.
- Relative paths are counted from the repository root.
- The test `tests/config/` guards the default values: local recording of values off, desk mode
  off, operator messages on with a 10 s limit, `STATE_DIR` = `state`, Relay under
  `https://relay.…`, the order of the Auth0 secret sources.

## Settings

The "Variable" column says whether an environment variable with the same name replaces the default value; "menu": it is also
set in Ustawienia › Opcje aplikacji (see above).

### Car and data sources

| Name | Default | Variable | Description |
|---|---|---|---|
| `CAR_PROFILE` | `corolla_hev` | yes | Car profile from `cars/<name>.json` (`corolla_hev`, `mx5_nc`, `symulator`); selects the data sources. The environment variable always wins over the choice saved on the Samochód screen (`state/car_selection.json`); the menu then does not change the car. A name without a `cars/<name>.json` file is skipped with a warning in the log when a car choice is saved; without one the app exits with the message `[car] no profile cars/<name>.json`. The default from `config.py` applies when there is neither a variable nor a saved choice |
| `CAR_SELECTION_PATH` | `car_selection.json` | no | File with the car choice, in `STATE_DIR` |
| `CAR_LIMITS_PATH` | `car_limits.json` | yes | The driver's threshold changes on top of the limits from the car profile, in `STATE_DIR` |
| `OBD_PORT` | `""` | yes | Port of the OBD adapter. Empty: any vLinker from `/dev/serial/by-id` (the source with `"port": "auto"` in the profile) |
| `RTL433_ARGS` | `["-F", "json", "-R", "161", "-f", "433920000"]` | no | `rtl_433` arguments for the tire pressure sensors |
| `TPMS_ID_MAP` | `{}` | no | Map of TPMS sensor identifiers to the wheels `fl`, `fr`, `rl`, `rr` |
| `RACEBOX_ENABLED` | `1` | yes, menu | `0` turns off the RaceBox GPS source |
| `RACEBOX_ADDRESS` | the team's RaceBox address (in `config.py`) | yes | BLE address of the device. Empty: scan by `RACEBOX_NAME_PREFIX` |
| `RACEBOX_NAME_PREFIX` | `RaceBox` | no | Beginning of the RaceBox name when scanning |
| `RACEBOX_LOG_EVERY` | `300.0` | no | Seconds between GPS status lines in the log (gaining and losing the fix are logged at once) |
| `CAR_KEY` | `car-95` | no | Name of the car to the outside; goes into `KAFKA_CLIENT_ID` |

### Screen and inputs

| Name | Default | Variable | Description |
|---|---|---|---|
| `DASH_SCREEN_NAME` | `HDMI-A-1` | no | The output the dash sits on: a connector name or a fragment of the monitor name/model (case-insensitive) |
| `DASH_SCREEN_INDEX` | `0` | no | Screen number, when the name matches none |
| `DASH_WINDOWED` | `0` | yes | `1`: the dash as a plain 1280×400 window with a title bar instead of full screen (desk). The window can be stretched; the picture scales uniformly |
| `INPUTS` | `keyboard` | yes | Input sources separated by commas: `keyboard` (USB keyboards from `/dev/input`, Linux only), `window` (keys pressed in the app window, desk). An unknown name is skipped with a warning |

### Lap timing and tracks

| Name | Default | Variable | Description |
|---|---|---|---|
| `GPS_MIN_LAP_TIME` | `10.0` | no | Seconds; shorter line crossings are ignored |
| `GPS_CROSSING_COOLDOWN` | `15.0` | no | Seconds until the same line can trigger again |
| `TRACK_PROFILES_DB` | `tracks/track_profiles.db` | no | Database of tracks in the car (`backend/tracks/repository.py`) |
| `TRACK_GATE_LENGTH_M` | `30.0` | no | Length of gates on a recorded track, metres |

### Sending to Chronoracer (Kafka)

How it works: [`chronoracer.md`](chronoracer.md#sending-measurements-kafka-topic-data).

| Name | Default | Variable | Description |
|---|---|---|---|
| `KAFKA_ENABLED` | `0` | yes, menu | `1` turns on sending (and reading flags). `--kafka` / `--no-kafka` of `start-dashboard.sh` set it: see below |
| `KAFKA_BOOTSTRAP` | `ingest.chronoracer.live:9094` | yes | Kafka address; locally `localhost:9092` |
| `KAFKA_SECURITY` | `sasl_ssl` | yes | `sasl_ssl` (TLS and Auth0) or `plaintext` (local broker without login) |
| `KAFKA_DATA_TOPIC` | `data` | no | Measurements topic |
| `KAFKA_CLIENT_ID` | `electra-car-95` (`electra-` + `CAR_KEY`) | yes | Kafka client identifier |
| `KAFKA_FLUSH_INTERVAL` | `0.5` | yes, menu | Seconds between sends; every tick sends one batch per sensor. A batch is at most 2 s |
| `KAFKA_OAUTH_CLIENT_ID` | constant in `config.py` | no | Client id of the Auth0 application (a public value of the contract) |
| `KAFKA_OAUTH_TOKEN_URL` | `https://chronoracer.eu.auth0.com/oauth/token` | no | Auth0 token address |
| `KAFKA_OAUTH_AUDIENCE` | `https://api.chronoracer.com` | no | Token audience |
| `KAFKA_OAUTH_CLIENT_SECRET` | `""` | via `OKTA_CLIENT_SECRET` | Auth0 client secret. The value from `OKTA_CLIENT_SECRET`, and when empty, from the gitignored `secrets_local.py` (in `backend/` or next to `config.py`) |
| `CAR_SA_KEY` | `""` | yes | Path to the car's service account key; without a secret in the environment the car uses it to read the secret from Secret Manager |
| `GCP_PROJECT` | `chronoracer` | no | Google project with the secret |
| `OKTA_SECRET_NAME` | `chronoracer-okta-oauth` | no | Name of the secret in Secret Manager |
| `KAFKA_SECRET_RETRY_S` | `30.0` | no | Seconds between attempts to read the secret, when it is missing |

### Operator flags and messages

How it works: [`chronoracer.md`](chronoracer.md#operator-flags-and-messages-kafka-topic-event).

| Name | Default | Variable | Description |
|---|---|---|---|
| `KAFKA_EVENTS_ENABLED` | `1` | yes, menu | `0` turns off reading the `event` topic, sending stays. Works only with `KAFKA_ENABLED=1` |
| `KAFKA_EVENT_TOPIC` | `event` | no | Topic of flags and messages |
| `OPERATOR_MESSAGE_MAX_LATE_S` | `10` | yes, menu | A message with a time that arrived later than this many seconds is not shown |

### Relay

How it works: [`chronoracer.md`](chronoracer.md#starting-the-race-from-the-car-relay).

| Name | Default | Variable | Description |
|---|---|---|---|
| `RELAY_URL` | `https://relay.chronoracer.live` | yes | Relay address for Ustawienia › Serwer wyścigu (race server). Login with the same client id and secret as Kafka, regardless of `KAFKA_ENABLED` |

### Local recording

Sessions and their laps are always saved. Recording of values is off by default; it is turned on
in Ustawienia › Opcje aplikacji › "Zapis danych z czujników", or with `DRIVE_STORE_ENABLED=1` in the environment
or in `.env`, which wins over the menu.

| Name | Default | Variable | Description |
|---|---|---|---|
| `DRIVE_STORE_ENABLED` | `0` | yes, menu | Full recording of every value and raw car response to the `DRIVE_DB_PATH` database; off: the database holds sessions and laps only |
| `DRIVE_DB_PATH` | `obd_logs/drives.db` | yes | Database file of sessions and laps (always written) and of this recording |

### Simulator

The `symulator` profile (`cars/symulator.json`) replaces the car and the RaceBox at a desk; it is selected with
`CAR_PROFILE=symulator` or on the Samochód screen.

| Name | Default | Variable | Description |
|---|---|---|---|
| `SIM_SENSOR_HZ` | `6` | yes | How often the simulator samples the channel state (like OBD in the car). An integer 1–2000; any other value is rejected (`ValueError` in `SimService`) |
| `SIM_GPS_HZ` | `25` | yes | How often it sends GPS frames (like the RaceBox). Range as above |

A higher Hz loads the bus, recording and the Kafka uplink, and does not change the course of the drive.

### State and paths

| Name | Default | Variable | Description |
|---|---|---|---|
| `STATE_DIR` | `state` | yes | Directory of the device state: driver profiles, limits, car choice, interface settings, launch options. Relative to the repository root or absolute |
| `APP_OPTIONS_PATH` | `app_options.json` | yes | The launch options saved by Ustawienia › Opcje aplikacji, in `STATE_DIR` |

The paths `CAR_LIMITS_PATH` and `CAR_SELECTION_PATH` are counted in `STATE_DIR`. `DRIVE_DB_PATH` and
`TRACK_PROFILES_DB` from the repository root.

## Launcher scripts

### start-dashboard.sh

The app's startup loop, meant for the labwc autostart on the Pi. The script:

1. changes to the directory it lives in (also in a worktree) and exits with no effect if
   `venv/bin/python -u main.py` is already running (protection against a second copy fighting for the adapter),
2. reads the gitignored `.env` next to it (`set -a`, `. ./.env`): plain `NAME=value` lines.
   Values from `.env` replace variables already set in the environment,
3. processes the flags:

   | Flag | Effect |
   |---|---|
   | `--kafka` | `KAFKA_ENABLED=1` |
   | `--no-kafka` | `KAFKA_ENABLED=0` |
   | other | the message `usage: ...` and code 2 |

   Flags win over `.env`. Without a flag, `KAFKA_ENABLED` from `.env` or from the environment applies, and when
   it is missing, what Ustawienia › Opcje aplikacji saved (`0` until it is turned on there),
4. runs in a loop, as long as `labwc` is running: `./venv/bin/python -u main.py`, after the app exits
   it waits 2 s and starts it again. `-u` turns off buffering, so that `tail -f app.log` does not lag
   by minutes.

The log goes to `app.log` in the repository directory (the app's stdout and stderr, every line with a date,
a time and a level letter). At every (re)start a file larger than 5 MB goes to `app.log.1`
(the previous `app.log.1` to `app.log.2`, older ones are deleted). `app.log` is in `.gitignore`.

Variables that are useful in `.env`: `CAR_SA_KEY` or `OKTA_CLIENT_SECRET` (the Auth0 secret), `RELAY_URL`.
The launch options are set in Ustawienia › Opcje aplikacji instead: one written in `.env` wins over the
app's choice and is greyed out in the menu.

Autostart: a comment in the script describes it as run from the labwc autostart. The autostart file
itself is not in this repository. The script should not be run by `lwrespawn` (its
`pgrep $1` with `$1=sh` always matches an existing shell, so the app would never start).

### restart-dashboard.sh

Stops the startup loop and the app, then starts `start-dashboard.sh` again. Just
killing the app is not enough: the loop would start it with the settings read at the Pi
start, so changes in `.env` or in the script would not take effect.

```sh
./restart-dashboard.sh              # just like autostart: no flags
./restart-dashboard.sh --kafka      # flags go to start-dashboard.sh
```

Allowed flags: `--kafka`, `--no-kafka` (any other gives `usage: ...` and code 2). What it does:

- requires a `labwc` session; without one it prints `no labwc session` and exits with code 1,
- collects the graphical session variables (`WAYLAND_DISPLAY`, `XDG_RUNTIME_DIR` and others) from the old loop or
  the app; when it finds none, it assumes `WAYLAND_DISPLAY=wayland-0` and `XDG_RUNTIME_DIR=/run/user/<uid>`,
- first ends the loop, then the app (SIGTERM, waits up to 10 s, then `kill -9`); the app
  on SIGTERM closes its services one by one,
- starts `start-dashboard.sh` through `setsid`, so the new process survives closing the terminal
  (it also works over SSH),
- waits up to 20 s for the `[main] screens` line in the new log and prints the beginning of the log; if that
  line is missing it shows the log and exits with code 1.

### tools/dash_pause.sh

Releases the OBD adapter for a measurement tool from `tools/`:

```sh
tools/dash_pause.sh pause    # freezes the startup loop and stops the app
tools/dash_pause.sh resume   # the loop starts the app again (after about 2 s)
```

### Other scripts

`scripts/` holds the 4G connectivity scripts of the SIM7600 modem (`sim7600-connect.sh` connects through QMI on
`wwan0`, `sim7600-watchdog.sh` restarts the `sim7600.service` service when `wwan0` has no connection)
and a description of the panel EDID (`README-cardash-edid.md`, `cardash-edid-fixed.bin`). The systemd service
definitions are not in the repository.

## Secrets and files kept out of git

These must not go into git (`.gitignore`):

| What | Why |
|---|---|
| `.env` | may contain `OKTA_CLIENT_SECRET` or the `CAR_SA_KEY` path |
| `secrets_local.py`, `backend/secrets_local.py` | a place for `OKTA_CLIENT_SECRET`; `config.py` looks for it in both |
| the car's service account key (`*-sa.json`, `*.iam.gserviceaccount.com.json`, `*.pem`, `*.key`) | allows reading the Auth0 secret from Secret Manager; keep it outside the repository (path in `CAR_SA_KEY`) |
| `state/` | device state: driver profiles, limits, car choice |
| `*.db`, `*.db-shm`, `*.db-wal` | local databases (drive recording, tracks) |
| `*.log`, `obd_logs/*` | logs (`app.log` and its rotations), drive recordings, the CSV files of sessions and the output of the measurement tools |

`config.py` contains no secret: `KAFKA_OAUTH_CLIENT_SECRET` always comes from the environment,
from `secrets_local.py` or from Secret Manager (`tests/config/test_config_secrets.py`). The test guards
that the environment wins over the file, that `secrets_local.py` works both in `backend/` and in the root,
and that a missing secret gives an empty string, not an exception. `tools/check_secret.py`
masks the secret and tokens until you pass `--show`.
