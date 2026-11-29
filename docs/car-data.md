# Car data

Where the app gets its values from, what they are called, what their thresholds are and how the car profile puts it all together. The flow through the bus is described in [architecture.md](architecture.md), sending to Chronoracer in [chronoracer.md](chronoracer.md), the settings variables in [configuration.md](configuration.md).

## Data sources

A data source is an object with the methods `channels()` (the set of keys it publishes), `start()` and `stop()`; it publishes `sensor/<key>` and events on the `TelemetryBus` in its own thread. The data source types known to the build are the keys of `FACTORIES` in `backend/cars/sources.py`:

| type | class | what it does | channels |
|---|---|---|---|
| `toyota_poll` | `ToyotaPollService` | polls the Corolla through a vLinker FS adapter (OBD, ELM327); also publishes `obd/raw` and `event/obd_status` | 30 |
| `racebox` | `RaceBoxService` | RaceBox Mini GPS over Bluetooth LE, 25 Hz; publishes `event/gps_fix` and `event/gps_sample` | 8 |
| `tpms_rtl433` | `TPMSService` | tire pressure from 433 MHz sensors through the `rtl_433` subprocess | 4 (only when `rtl_433` is in `PATH`) |
| `sim` | `SimService` | a desk simulator: all the car and GPS channels | 51 |

`start_sources(profile, bus, cfg)` goes through the `sources` list of the car profile, in order:

1. `racebox` is skipped when `RACEBOX_ENABLED=0` (the only switch in `_SWITCH`).
2. A type without a factory is skipped with a warning in the log (`source type ... not available on this build — skipped`); the rest of the profile starts normally.
3. The data source gets a `_SourceBus`, that is a bus that **drops a `sensor/<key>` the data source does not own**. The `event/...` and `obd/raw` topics pass unchanged.
4. From the `channels()` of the data source the `skip` field of its profile entry is subtracted; the rest stays its property. A key already announced earlier by another data source belongs to the first one (a log entry), and the later data source has it blocked in its `_SourceBus`. The rule: **one channel, one owner**, decided by the order in the profile.
5. `start()` is called.

The result is `StartedSources`: `services` (type → service), `available` (the set of keys the car really has) and `owner` (key → data source type). `owner` feeds `AppStatus` (the data source state on the Samochód (car) screen), `available` feeds the channel registry. The `port` fields in the `toyota_poll` entry (`auto` = `OBD_PORT` from `config.py`) and `skip` are the only entry options the code reads.

The lap timing values (`sensor/gps_lap_distance`, `gps_track_progress`, `gps_delta_best`) are published in a race by `BusTimingSink` straight to the bus, outside `_SourceBus`, so no data source owns them.

## Corolla: polling over OBD

`backend/data_sources/toyota_poll_service.py`. The gateway of the Corolla (2023, 2.0 hybrid) blocks broadcast CAN traffic on the OBD port, so the service listens to nothing: it asks a specific module for each value and reads the reply.

**Adapter and link.** The port is `OBD_PORT` if it exists, otherwise the first `/dev/serial/by-id/*vLinker*` (`resolve_port`). Connection: `pyserial`, 115200 baud, non-blocking reads (`in_waiting` and a short sleep). After the port is opened, `set_low_latency` asks the USB-serial driver to hand over bytes immediately: the FTDI chip of the vLinker otherwise buffers for up to 16 ms before passing on the reply. ELM initialisation: `ATZ` (the reply must contain `ELM327`), `ATE0`, `ATL0`, `ATS0`, `ATH0`, `ATSP6`, `ATCAF1`, `ATAT2`, `ATST19`. A link error or a missing adapter: a retry every 5 s, a warning in the log once per new problem. No reply at all for 4 s causes the link to be initialised again. The link state goes out as `event/obd_status` (`connected`, `via: "elm-poll-toyota"`, `port`).

**Polling cycle.** Each cycle sends the whole `FAST` list and one item from `SLOW`, in turn (round-robin), so the slow channels do not hold up the fast ones. A `SLOW` item for the same module as the first one of `FAST` goes at the start, any other at the end. Requests to one module are grouped so that the header (`ATSH`) changes rarely. The ELM "expected responses" digit (the number of frames) is appended to the request, so the ELM returns right after the last frame instead of waiting for the timeout; the module gives the measurement: `2104` took 125 ms without the digit and 22 ms with it. A `SLOW` item that gave no reply 5 times in a row is skipped and checked again every 200 cycles. Every 60 s the actual rate of the `FAST` cycle goes to the log (`[ToyotaPoll] fast cycle ... Hz`); `tools/toyota_poll_probe.py` shows the same live. Each `SLOW` item thus returns every 17 cycles.

**The `FAST` list** (seven requests, 12 channels):

| module | request | channels |
|---|---|---|
| ABS 7B0 | `2106` | `steering_angle` |
| ABS 7B0 | `2104` | `brake_pressure_raw`, `brake_pressure_raw_b` |
| ABS 7B0 | `2103` | `wheel_speed_fr`, `_fl`, `_rr`, `_rl` (byte × 1.27) |
| ABS 7B0 | `2105` | `accel_long`, `accel_lat` ((byte − 128) × 0.1 m/s²) |
| 7DF | `0149` | `accel_pedal` (rescaled: raw 40 = 0 %, 171 = 100 %) |
| 7DF | `010D` | `speed` |
| 7DF | `010C` | `rpm` |

**The `SLOW` list** (17 items, 18 channels): `210F` from EPS 7A1 (`steering_torque_raw`); from 7DF: `015B` (`hv_battery_soc`), `0105` (`coolant_temp`), `015C` (`oil_temp`), `010F` (`intake_temp`), `0111` (`throttle`), `0104` (`engine_load`), `0110` (`maf`), `010E` (`ignition_timing`), `0106` and `0107` (`fuel_trim_short`, `fuel_trim_long`), `0144` (`lambda_target`), `0134` (`lambda`, `o2_current`), `0133` (`baro_pressure`), `0142` (`battery_voltage`), `0146` (`ambient_temp`); `221022` from the instrument cluster 7C0 (UDS 0x22, litres in the tank: `fuel_l`).

- Mode 01 requests go functionally to 7DF (the car does not answer modules 7E0 and 7E2 directly); for 7DF the ELM works with headers (`ATH1`), so that it is known which controller answered. When several controllers answer a PID, the one from the `ECU_FOR` table counts (engine 7E8; `0146` from the hybrid 7EA), because the values differ. Requests to physical modules go without headers.
- `fuel_l` is the average of the last 10 readings (`_Averaged`): the sensor in the tank jumps by a few litres when the fuel sloshes. The buffer is cleared on every new link.
- Every successful reply is published as `obd/raw` (`module`, `request`, `hex`), so that calibrations can be applied retroactively to saved drives (read by `DriveStore`).
- The channels `brake_pressure` (bar), `brake_switch`, `clutch_switch` have definitions, but the service does not publish them.

## RaceBox (GPS)

`backend/data_sources/racebox_service.py`: RaceBox Mini as the GPS. Its own thread with an `asyncio` loop and the `bleak` library; UBX frames (`0xB5 0x62`, class `0xFF`, id `0x01`, length 80, Fletcher checksum) arrive as notifications of the Nordic UART service. `RaceBoxFramer` assembles the chunks into whole frames and rejects those with a bad checksum, `decode_data_message` turns the 80 bytes into units (degrees, m, km/h, PDOP, `iTOW`), `bus_updates` translates them into publications.

- Device: the address from `RACEBOX_ADDRESS`; an empty address means scanning by the name prefix `RACEBOX_NAME_PREFIX` (`RaceBox`). The scan lasts at most 3 s, the connection 12 s. After a disconnect or an error, retries with a growing pause 2 → 4 → 8 → ... → 30 s, and after a successful connection the pause returns to 2 s. If the device is held by a BlueZ link left over from a previous process, the service disconnects it through D-Bus and scans again.
- Publications for every frame: `sensor/gps_lat`, `gps_longitude`, `gps_speed` (km/h), `gps_heading`, `gps_alt` (m above sea level) **only with a fix** (2D or 3D); always `sensor/gps_sats`, `gps_pdop` (the RaceBox does not give HDOP, the channel carries PDOP) and `gps_fix_quality` (0 none, 2 or 3 when there is one), and in addition `event/gps_fix` (`fix`, `quality` 0/1/2, `sats`, `hdop`) and `event/gps_sample` (`itow_ms`, `lat`, `lon`, `speed_kmh`, `heading_deg`, `fix`, `sats`, `hacc_m`), which goes out also without a fix: lap timing and track recording use it (`backend/gps/feed.py`).
- The IMU data (g-forces, angular rate) and the RaceBox battery state are decoded but not published: there are no channels for them.
- In the log: one line on acquiring or losing a fix, otherwise every `RACEBOX_LOG_EVERY` (300 s).

## TPMS

`backend/data_sources/tpms_service.py`: the tire pressure sensors transmit on 433 MHz. The service starts the `rtl_433` subprocess with the arguments from `RTL433_ARGS` (by default `-F json -R 161 -f 433920000`, an RTL-SDR receiver), reads its JSON line by line and restarts it after a crash after 5 s. `channels()` returns the four keys `tire_pressure_fl/fr/rl/rr` only when the `rtl_433` program is in `PATH`; without it the service announces no channels.

- A sensor identifier is assigned to a wheel by `TPMS_ID_MAP` (`{"0xABCD1234": "fl", ...}`). For a known wheel `sensor/tire_pressure_<wheel>` (psi × 0.0689476 = bar) and `sensor/tpms_temp_<wheel>` (°C) are published. For an unknown sensor: `sensor/tpms_unknown_<ID, 8 hex digits>` (pressure in bar), so that the ID can be read from the log. The default `TPMS_ID_MAP` is empty, so without filling it in no `tire_pressure_*` gets a value.
- Only `tire_pressure_*` are defined channels. `tpms_temp_*` and `tpms_unknown_*` have no definitions, so they get no gauge, alarm or sending to Chronoracer, but they do go into `StateStore`.
- The sensors transmit rarely, so the tire value is considered out of date only after 600 s (other channels after 30 s; `backend/channels/stale.py`).
- Of the profiles, `tpms_rtl433` is used only in `mx5_nc`.

## Simulator

`backend/data_sources/sim/` (`SimService`, type `sim`, profile `cars/symulator.json`): one data source imitates the car and the RaceBox at once, so that the gauges, the local recording and the sending to Chronoracer can be checked without the car. It announces 51 channels, that is all those in the definitions except the 5 lap timing channels (`gps_lap_distance`, `gps_session_distance`, `gps_delta_best`, `gps_predicted_time`, `gps_track_progress`), which it must not take over in a race.

- **43 car channels** are a random walk: start in the middle of the channel range (`min`–`max` from the definition), a step with a normal distribution with σ = 1 % of the range, reflected at the ends of the range. A channel without a range (`brake_switch`, `clutch_switch`, `o2_current`) wanders around 0 with σ = 1. Published every `1 / SIM_SENSOR_HZ`. The channel values are not consistent with each other (the speed does not follow from the rpm or from the GPS).
- **8 GPS channels** come from a circle with a radius of 30 m around the point (50.8130; 20.7310) near Tor Kielce (the Kielce track), circled once per 60 s (3D fix, 14 satellites, PDOP 0.9, accuracy 1 m), published by the same `bus_updates` function as the RaceBox, so together with `event/gps_fix` and `event/gps_sample`; the rate is `SIM_GPS_HZ`.
- The rates from `config.py`: `SIM_SENSOR_HZ` (6 by default, like the Corolla polling) and `SIM_GPS_HZ` (25, like the RaceBox); each must be an integer 1–2000, otherwise the factory raises `ValueError` and the app does not start. The rate is how often the channels are sampled; every sample is one step of the random walk, so at a higher rate the values also wander faster.
- At startup it publishes `event/obd_status` (`connected`, `via: "sim"`).

## Channels

`backend/channels/definitions.py`: a channel is described once, in the `CHANNELS` list (56 definitions, the order of the list is the order in the menu within a group). A definition contains no thresholds; those belong to the car.

| field | meaning |
|---|---|
| `key` | the key on the bus (`sensor/<key>`) |
| `label`, `short` | the full name and the abbreviation on the gauge |
| `unit` | unit |
| `group` | the group in the menu: Kierowca (driver) (9), Prędkość i dynamika (speed and dynamics) (7), Temperatury (temperatures) (8), Silnik (engine) (11), Hybryda i paliwo (hybrid and fuel) (4), Opony (tires) (4), GPS (13) |
| `min`, `max` | the general scale (may be empty) |
| `direction` | `high` (dangerously high) or `low` (dangerously low; `oil_pressure`, `tire_pressure_*`) |
| `gauge` | whether the channel can be shown on a gauge (38 yes, 18 no: among others all the GPS ones) |
| `source` | the kind of data source it usually comes from (`obd`, `rear`, `main`, `tpms`, `analog`); `DriveStore` keeps it with every channel it records |
| `kafka_id` | the channel name (`sensor_id`) in the `data` topic of the Chronoracer Kafka and the table in the server database |

`kafka_id` is at most 12 ASCII characters (`^[A-Za-z0-9_-]{1,12}$`, guarded by `tests/channels/test_channel_definitions.py`, together with uniqueness). A key that fits is its own `kafka_id`; 32 channels have a shortened name (e.g. `steering_angle` → `steer_angle`, `gps_longitude` → `gps_lon`). In the app `kafka_id` is used only by the Kafka producer. `BY_KEY` is the index by key.

`RENAMES` maps old key names to current ones (e.g. `obd_coolant_temp` → `coolant_temp`); it is used by `rename(key)` in one-off migrations and old recordings, the running app does not consult it.

**`ChannelRegistry`** (`registry.py`) is the one list of the car's channels for everybody: the gauge menu, alarms, recording and sending. It combines the definitions, the car limits (`CarProfile`) and the set of keys that the started data sources publish:

- `entries()`: the channels with `gauge` that the car has, in group order; each entry has `min`/`max` (the car limit or the scale from the definition), `alarmDirection`, `warning`, `alarm`, `warningHi`, `alarmHi` (empty when not set);
- `entry(key)`: the entry of any described key;
- `thresholds()`: the car channels with at least one threshold, in the shape read by `SensorAlarms` (the alarm rules in [architecture.md](architecture.md#sensor-alarms));
- `catalog()`: all 56 definitions with the status `live` (the car has this channel) or `planned` and an owner; used by `DriveStore`;
- `set_limit(key, values)` saves a threshold through the profile and calls the `on_change` listeners (the gauges and alarms refresh their thresholds).

Channels with no data source in a real car: `brake_pressure`, `brake_switch`, `clutch_switch`, `brake_temp_*`, `oil_pressure`, `fuel_level`, and of the lap timing channels `gps_session_distance` and `gps_predicted_time` (nobody publishes them). The rest have an owner in one of the data sources or in `BusTimingSink`.

## Car profiles and limits

A car profile is `cars/<id>.json`:

| field | meaning |
|---|---|
| `name` | the name shown to the driver (`<id>` by default) |
| `sources` | a list of entries `{"type": ..., ...}` started in that order; options: `port` (`toyota_poll`), `skip` (a list of keys this data source does not own) |
| `limits` | a dictionary `key → {min, max, warning, alarm, warningHi, alarmHi, direction}` |
| `hidden` | `true` leaves the profile off the list on the Samochód screen (it can still be chosen through `CAR_PROFILE`); none of the three profiles sets it |

The `limits` fields are cleaned (`_clean`): a number or `null` (no threshold), `direction` only `high` or `low`; the rest is rejected. `warning` is the warning threshold, `alarm` the alarm threshold; for `direction: low` the warning must lie higher than the alarm (enforced by the thresholds screen). Keys with other names in the profile (e.g. `_note`) are ignored by the code.

**Code:** `backend/cars/catalog.py` (`CarCatalog`: the list of profiles sorted in Polish name order, `get`; `SOURCE_LABELS` and `source_role`: `racebox` is "gps", `sim` is "both", the rest "car"), `profile.py` (`CarProfile`, `load_profile`), `selection.py` (`JsonCarSelection`, `resolve_car`), `sources.py`, `contracts.py`.

**Thresholds changed by the driver** (Ustawienia › Progi alarmów, Settings › Alarm thresholds) go to `state/car_limits.json`, separately for each car: `{"<car id>": {"<key>": {"warning": ..., "alarm": ...}}}`. `CarProfile.limits()` takes `limits` from the profile and overlays the fields from this file on them. A save changes only the given fields, goes through a temporary file and `os.replace`, and an unreadable file is not overwritten (the screen shows that it was not saved).

**Car selection at startup** (`resolve_car`): the environment variable `CAR_PROFILE`, if it points to an existing profile; otherwise the remembered selection from `state/car_selection.json`; otherwise `config.CAR_PROFILE` (`corolla_hev` by default). A name without a `cars/<name>.json` file is reported in the log and skipped. An exception: a wrong name in the `CAR_PROFILE` variable with no remembered selection ends the app with the message `[car] no profile cars/<name>.json`, because the same variable also sets the default value in `config.py`. On the Samochód screen the driver chooses a car from the list: the selection is saved and the app restarts (`ExecRestarter`), to close the data sources of the old car and start those of the new one from scratch. When the car was named by the `CAR_PROFILE` variable, the menu will not carry out the change (it shows a message).

| profile | `name` | data sources | notes |
|---|---|---|---|
| `corolla_hev` | Toyota Corolla 2.0 Hybrid 2023 | `toyota_poll` (port `auto`), `racebox` | thresholds: `coolant_temp` 105/113, `oil_temp` 120/130, `intake_temp` 60/70 (warning/alarm); scales `rpm` 6500, `speed` and `wheel_speed_*` 200, `fuel_l` 45 |
| `mx5_nc` | Mazda MX-5 NC 2.0 2007 | `mx5_can_sniff` (`skip: ["coolant_temp"]`), `analog_addons`, `tpms_rtl433`, `racebox` | thresholds for rpm, temperatures, oil pressure, brake temperatures and tire pressures |
| `symulator` | Symulator (biurko) (Simulator (desk)) | `sim` | the same thresholds as the Corolla plus oil pressure, brake temperatures and tire pressures |

**`mx5_nc` and the missing data sources.** `FACTORIES` has no factories for `mx5_can_sniff` or `analog_addons`. For each of them `start_sources` writes the warning `source type ... not available on this build — skipped` to the log and moves on, so this car works only with `tpms_rtl433` and `racebox`: it has the `tire_pressure_*` channels (as long as there is `rtl_433`) and GPS. The `skip` field at `mx5_can_sniff` has no effect, because that data source is not created. The limits from the file for channels the car does not have (rpm, temperatures, oil pressure, brakes) do nothing: the registry shows and alarms only channels that some data source really publishes. The Samochód screen knows the labels of both types (`SOURCE_LABELS`) and in the side panel shows "brak danych" (no data) next to them when this car is selected.
