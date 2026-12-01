# Architecture

How the app works inside: where the data comes from, who reads it, how a key press reaches the screen and where everything lives on disk. For the short version in pictures, start with [how-it-works.md](how-it-works.md). Operation from the driver's point of view is in [usage.md](usage.md), data sources and channels in [car-data.md](car-data.md), sending to Chronoracer in [chronoracer.md](chronoracer.md), settings in [configuration.md](configuration.md).

The app is Python 3.12 + PySide6 (Qt Quick). The logic lives in `backend/` as plain Python, and the QML in `frontend/` only draws what it gets from Python.

## Data flow

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontFamily":"Helvetica, Arial","fontSize":"15px","primaryColor":"#f1f5f9","primaryTextColor":"#0f172a","primaryBorderColor":"#94a3b8","lineColor":"#64748b","clusterBkg":"#f8fafc","clusterBorder":"#cbd5e1","titleColor":"#334155","edgeLabelBackground":"#ffffff"}}}%%
flowchart TB
    subgraph SRC["Data sources · one thread each"]
        TP["ToyotaPollService<br/>sensor/…<br/>obd/raw<br/>event/obd_status"]
        RB["RaceBoxService<br/>sensor/gps_…<br/>event/gps_fix<br/>event/gps_sample"]
        TPMS["TPMSService<br/>sensor/tire_pressure_…<br/>sensor/tpms_…"]
        SIM["SimService<br/>sensor/…<br/>event/obd_status<br/>event/gps_fix<br/>event/gps_sample"]
    end

    BUS{{"TelemetryBus<br/>publish() calls subscribers<br/>in the publisher's thread"}}

    SS["StateStore"]
    AL["SensorAlarms"]
    KAF["KafkaTelemetryService"]
    REC["DriveStore<br/>RawSampleRecorder"]
    GF["GpsFeed"]
    RD["DashViewModel<br/>AppStatus<br/>LocalCsvLoggerService"]
    KP["kafka-producer thread"]
    WT["write threads"]
    TR["TrackRecorder"]
    LT["GateLapTimer"]
    SINK["BusTimingSink<br/>event/timing_reset<br/>event/lap_started<br/>event/sector_crossed<br/>event/lap_completed<br/>sensor/gps_lap_distance<br/>sensor/gps_track_progress<br/>sensor/gps_delta_best"]

    TP & RB & TPMS & SIM --> BUS
    BUS -- "sensor/" --> SS & AL & KAF
    BUS -- "sensor/ · obd/raw<br/>event/lap_completed" --> REC
    BUS -- "event/gps_sample" --> GF
    SS -- "read by" --> RD
    KAF -- "queue" --> KP
    REC -- "queues" --> WT
    GF --> TR
    GF -- "in a race" --> LT
    LT --> SINK
    SINK --> BUS

    classDef src fill:#dbeafe,stroke:#3b82f6,color:#1e3a8a
    classDef bus fill:#fde68a,stroke:#d97706,color:#78350f,stroke-width:2px
    classDef read fill:#dcfce7,stroke:#16a34a,color:#14532d
    class TP,RB,TPMS,SIM src
    class BUS bus
    class SS,AL,KAF,REC,GF,RD,KP,WT,TR,LT,SINK read
```

The view models live on the GUI thread. This is what feeds each of them:

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontFamily":"Helvetica, Arial","fontSize":"15px","primaryColor":"#f1f5f9","primaryTextColor":"#0f172a","primaryBorderColor":"#94a3b8","lineColor":"#64748b","clusterBkg":"#f8fafc","clusterBorder":"#cbd5e1","titleColor":"#334155","edgeLabelBackground":"#ffffff"}}}%%
flowchart LR
    SS["StateStore"]
    AL["SensorAlarms"]
    BUS{{"TelemetryBus"}}
    NAV["Navigator<br/>the menu's screens"]
    NET["wifi-probe thread<br/>Kafka link state"]

    subgraph GUI["GUI thread · the view models"]
        direction TB
        DVM["DashViewModel"]
        AVM["AlarmsViewModel"]
        GVM["GpsViewModel"]
        TVM["TimingViewModel"]
        OVM["OperatorMessagesViewModel"]
        MVM["MenuViewModel"]
        CVM["ConnectivityViewModel"]
    end

    QML["QML<br/>DashWindow.qml"]

    SS -- "read every 42 ms" --> DVM
    AL -- "read every 42 ms" --> AVM
    BUS -- "sensor/gps_lat<br/>sensor/gps_longitude<br/>event/gps_fix" --> GVM
    BUS -- "event/timing_reset<br/>event/lap_started<br/>event/sector_crossed<br/>event/lap_completed<br/>sensor/gps_delta_best" --> TVM
    BUS -- "event/operator_command<br/>from the kafka-events thread" --> OVM
    NAV --> MVM
    NET --> CVM
    DVM & AVM & GVM & TVM & OVM & MVM & CVM --> QML

    classDef bus fill:#fde68a,stroke:#d97706,color:#78350f,stroke-width:2px
    classDef read fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef ui fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
    classDef def fill:#f1f5f9,stroke:#64748b,color:#0f172a
    class BUS bus
    class SS,AL read
    class NAV,NET def
    class DVM,AVM,GVM,TVM,OVM,MVM,CVM,QML ui
```

The colours are those of [how-it-works.md](how-it-works.md): blue data sources, yellow the bus, green readers, purple the screen. That file also says how to view Mermaid diagrams outside GitHub.

The bus is the only place through which the data sources talk to the rest of the app. A data source knows nothing about the readers, and a reader knows nothing about the data sources.

### Topics

| topic | data | published by |
|---|---|---|
| `sensor/<key>` | `float`, channel value (keys in `backend/channels/definitions.py`) | data sources; `BusTimingSink` (`sensor/gps_lap_distance`, `gps_track_progress`, `gps_delta_best`) |
| `event/<type>` | `dict` | data sources (`event/obd_status`, `event/gps_fix`, `event/gps_sample`), lap timing (`event/timing_reset`, `lap_started`, `sector_crossed`, `lap_completed`), the Kafka consumer (`event/operator_command`) |
| `obd/raw` | `dict` `{module, request, hex}` | `ToyotaPollService`: the raw reply of the car; read by `DriveStore` |

### The bus

`TelemetryBus` has two subscription tables under one `RLock`: exact topics (`subscribe`, `unsubscribe`) and prefixes (`subscribe_prefix`, `unsubscribe_prefix`). `publish(topic, data)` copies the lists of matching callbacks under the lock, releases it and calls each callback `cb(topic, data)` **synchronously in the publisher's thread**. An exception in a callback is logged and does not interrupt the others. Consequences:

- callbacks must be fast; they queue long work themselves (`KafkaTelemetryService`, `DriveStore`, `RawSampleRecorder` have queues and their own threads);
- Qt objects must not be touched directly from a callback: `GpsViewModel` and `TimingViewModel` pass events to the GUI thread through `QMetaObject.invokeMethod(..., Qt.QueuedConnection)` or a queued signal; `OperatorMessagesViewModel` puts the event in a queue that it empties in its own tick on the GUI thread.

### StateStore

`StateStore` (`backend/data_bus/state_store.py`) subscribes to `sensor/`. It keeps the last value of each key (`get_sensor_values()`) and the moment it was received on the `time.monotonic()` clock (`get_sensor_timestamps()`). It may be read from any thread: everything is under an `RLock` and copies are returned. The timestamps are monotonic because the Raspberry Pi has no RTC clock, and wall-clock time jumps after NTP or GPS.

### Who reads, and on which thread

| reader | from where | thread |
|---|---|---|
| `DashViewModel` (values for the gauges) | `StateStore`, 42 ms timer; only keys fresher than `sensor_stale_after(key)` (30 s, tires 600 s; `backend/channels/stale.py`) get into the values | GUI |
| `SensorAlarms` | `sensor/` from the bus | publisher thread (under its own lock) |
| `AlarmsViewModel` | `SensorAlarms.active()`, 42 ms timer | GUI |
| `GpsViewModel` | `sensor/gps_lat`, `sensor/gps_longitude`, `event/gps_fix` | publisher, then GUI |
| `AppStatus` (home screen, car panel) | timestamps from `StateStore`, the last `GpsFeed` sample, alarms | GUI (when the screen refreshes) |
| `KafkaTelemetryService` | `sensor/` from the bus → `SensorBatcher` → `kafka-producer` thread | publisher → producer thread |
| `GpsFeed` | `event/gps_sample` → listeners: `TrackRecorder`, `GateLapTimer` | RaceBox thread (simulator: `SimThread`) |
| `BusTimingSink` → `TimingViewModel`, `DriveStore` | topics `event/lap_*` etc. | RaceBox thread (timing), then GUI or a queue |
| `DriveStore`, `RawSampleRecorder` | `sensor/`, `obd/raw`, `event/lap_completed` → queue → write thread | publisher → write thread |
| `LocalCsvLoggerService` | `StateStore` every `CSV_LOG_PERIOD` s | `csv-logger` thread |
| `OperatorMessagesViewModel` | `event/operator_command` | `kafka-events` thread → queue → GUI |
| `ConnectivityViewModel` | Wi-Fi probe in the `wifi-probe` thread, Kafka state from a 2 s timer | probe thread → GUI |

Data source threads: `ToyotaPoll`, `RaceBoxService` (its own asyncio loop and `bleak`), `TPMSService` (the `rtl_433` subprocess), `SimThread`. Input threads: one per keyboard and a thread scanning `/dev/input` (`KeyboardInput`); `WindowKeyInput` runs on the GUI thread.

## Packages

| package | what it contains |
|---|---|
| `backend/app` | app startup and wiring: `bootstrap.py` (`run()`), `wiring.py` (`build_menu`, `build_server_race`), ports (`ports.py`, `dashboard_ports.py`), `state_dir.py`, `status.py` (`AppStatus`), `restart.py` (`ExecRestarter`), `wifi.py`, `logsetup.py` |
| `backend/cars` | car profiles: `catalog.py` (list of `cars/*.json`), `profile.py` (data sources and thresholds, `car_limits.json`), `selection.py` (car selection), `sources.py` (starting the data sources, `FACTORIES`), `contracts.py` |
| `backend/channels` | `definitions.py` (56 channel definitions), `registry.py` (`ChannelRegistry`), `stale.py` (after what time a reading is out of date) |
| `backend/dash` | everything that concerns the gauges: `sensor_alarms.py`, `driver_manager.py` (driver profiles and layouts), `modules.py` (the slot module registry), `operator_messages.py` (`MessageBoard`: the flag and message rules), `ui_settings.py` (night mode), `fonts.py` |
| `backend/dash/viewmodels` | Qt objects for QML: `DashViewModel`, `AlarmsViewModel`, `GpsViewModel`, `ConnectivityViewModel`, `OperatorMessagesViewModel`, `TimingViewModel` |
| `backend/data_bus` | `TelemetryBus`, `StateStore` |
| `backend/data_sources` | `toyota_poll_service.py`, `racebox_service.py`, `tpms_service.py`, `sim/` (simulator) |
| `backend/gps` | `GpsSample`, `GpsFeed` with the adapter (`feed.py`), the rule "what the car can do between fixes" (`motion.py`) |
| `backend/inputs` | the input contract and the action dictionary (`base.py`), `keyboard.py`, `window.py`, `make_inputs` |
| `backend/kafka` | sending to Chronoracer: producer, batcher, Avro codec, operator event consumer, secret reading (described in [chronoracer.md](chronoracer.md)) |
| `backend/menu` | the menu: screen stack, widgets, formatting, router, the view model for QML (`viewmodel.py`) |
| `backend/menu/screens` | the app screens and their factory |
| `backend/modes` | the Jazda and Wyścig (drive and race) modes |
| `backend/recording` | local recording: `drive_store.py`, `raw_sample_recorder.py`, `local_csv_logger.py`; `export.py` (a session's CSV files) |
| `backend/relay` | starting the race on the server: Relay client, identifiers, `ServerRace` ([chronoracer.md](chronoracer.md)) |
| `backend/sessions` | sessions: `SessionManager`, contracts, model, read-only repository |
| `backend/timing` | lap timing from GPS: `GateLapTimer`, `LapProgress`, result sinks |
| `backend/tracks` | tracks: model, file format, SQLite repository, recording, geometry |
| `frontend/` | QML. Modules with a `qmldir` file: `common` (the `Theme` singleton), `dash` (`DashView`, `GaugeSlot`, `OperatorStrip`), `menu` (`MenuView`). The `components/` directory (`RaceStrip`, `SplashScreen`) is imported by a relative path, without `qmldir` |
| `tools/` | helper scripts run by hand (list in "Tests and tools") |
| `tests/` | pytest tests, one directory per package |

## Startup and wiring

`main.py` calls `backend.app.bootstrap.run(sys.argv)`. `run()` does, in order:

1. `setup_logging()` (one log format on stderr, redirected in the car by `start-dashboard.sh` to `app.log`), clears the Qt Location cache, creates the `QApplication`, registers the fonts from `assets/fonts` (`register_fonts`).
2. Creates `TelemetryBus`, `StateStore` and `SensorAlarms` (without thresholds; step 7 sets them).
3. State directory: `prepare_state_dir(ROOT, config.STATE_DIR)` creates `state/` and moves the known state files into it if they lie loose in the root directory (never onto an existing file). `DriverManager` is created (`state/driver_profiles.json`).
4. When `KAFKA_ENABLED`: `kafka_uplink.from_config(bus, config)` and `start()` (the producer starts when there is a secret; see [chronoracer.md](chronoracer.md)).
5. Car selection: `CarCatalog`, `JsonCarSelection` (`state/car_selection.json`), `resolve_car(CAR_PROFILE from the environment, remembered choice, config.CAR_PROFILE, catalog)`, `load_profile`. The environment variable wins over the remembered selection, which wins over the default. When the environment named the car, the menu cannot change it (`car_pinned`).
6. Data sources: `start_sources(car, bus, cfg)` starts the data sources from the profile (rules in [car-data.md](car-data.md)). `cfg` is a dictionary of all the upper-case names from `config.py`.
7. Channel registry: `migrate_sensor_profiles`, `ChannelRegistry(car, sources.available, sources.owner)`, then `sensor_alarms.update_profiles(registry.thresholds())`.
8. Local recording. `DriveStore` always runs (`make_drive_store`) and saves sessions and their laps; with `DRIVE_STORE_ENABLED` it also saves every value and raw car reply. Behind their own switches in `config.py`: `LocalCsvLoggerService` (`CSV_LOG_ENABLED`) and `RawSampleRecorder` (`RAW_SAMPLE_LOG`). `DriveStore` and `RawSampleRecorder` go on the session recorder list.
9. The QML engine and view models: `AlarmsViewModel`, `OperatorMessagesViewModel`, `DashViewModel`, `ConnectivityViewModel` (with the Wi-Fi probe thread started), `GpsViewModel`.
10. Menu: `ExecRestarter`, `build_menu(...)` (below), `MenuViewModel`, `TimingViewModel`, `dash.set_editable(False)`.
11. Context properties (`context_properties(...)`), loading `frontend/DashWindow.qml`; a load error ends `run()` with code -1.
12. Window: the screen is chosen by connector name `DASH_SCREEN_NAME` (a substring of the name, manufacturer or model), with a fallback in `DASH_SCREEN_INDEX`; `show_dash_window` in the car shows a borderless full-screen window, with `DASH_WINDOWED` as a normal window with a title bar.
13. Inputs: `make_inputs(config.INPUTS, emit)`; `emit` queues the action to the `MenuViewModel.input` slot on the GUI thread. Each input gets `start()`.
14. Shutdown: `_cleanup_services` stops in order the menu (leaving a mode ends the session), `menu_vm`, `timing_vm`, `connectivity`, the inputs, Kafka, the data sources, CSV, `DriveStore`, `RawSampleRecorder`; the failure of one does not stop the rest, and the function runs once. It is hooked to `aboutToQuit`, to SIGTERM and SIGINT (both call `app.quit()`) and to the restart after a car change. After `app.exec()` the QML scene is deleted first.

### Building the menu: `backend/app/wiring.py`

`build_menu(...)` creates `GpsFeed` (and starts it), `GateLapTimer` (`GPS_MIN_LAP_TIME`, `GPS_CROSSING_COOLDOWN`), `SqliteTrackRepository` (`TRACK_PROFILES_DB`), `TrackRecorder` (attached as a `GpsFeed` listener, records only between `start()` and `stop()`), `SessionManager` with the recorders, `SqliteSessionRepository` (`DRIVE_DB_PATH`; also the track screens' `TrackSessions`), `CsvSessionExporter` (the CSV files next to `DRIVE_DB_PATH`), `AppStatus`. It puts all of that into `AppDeps` (together with the port adapters, `BusTimingSink`, the car catalog, the car selection, the restarter), builds `AppScreens` and returns `Menu` (navigator, screens, GPS, timer, tracks, sessions, recorder) with a `stop()` method (closes the navigator, stops `GpsFeed`). Nothing here starts a mode or a session: the app starts on the main menu with the lap timer disarmed.

`build_server_race(config, driver_manager)` returns `ServerRace` or `None` when the car has no way to log in to Relay.

### Ports

The screens know neither `DashViewModel` nor the channel registry, only the narrow protocols from `backend/app/ports.py`; the adapters in `backend/app/dashboard_ports.py` translate them into the existing classes.

| port | what it does | adapter |
|---|---|---|
| `DashPort` | `send(action)`, `ack_pending()`, `set_editable()`, `level()`, `open_layout()`, `save_layout()` | `DashboardDashPort` (`DashViewModel`, `AlarmsViewModel`, `OperatorMessagesViewModel`) |
| `ProfilesPort` | driver profiles: list, active, change, create, delete | `DriverProfilesPort` |
| `LayoutsPort` | layouts of the active profile: add, rename, delete (at most `MAX_CONFIGS`) | `DriverLayoutsPort` |
| `LimitsPort` | channel thresholds (`ChannelLimit`), `apply(key, warning, alarm)`; rejects a warning lying on the wrong side of the alarm | `RegistryLimitsPort` (`ChannelRegistry.set_limit`) |
| `NightPort` | night mode | `DashboardNightPort` |
| `StatusProvider` | `status()`: car, GPS fix, satellites, "obd", alarm, which data sources deliver data | `AppStatus` |
| `ServerRacePort` | server race state, `refresh()`, `plan()`, `start()` | `ServerRace` |

`AppStatus` considers a data source to be delivering when any of its channels changed within `FRESH_SECS` (5 s). A GPS fix counts only when the GPS data source delivers data.

## Screen: QML and view models

Seven names reach QML (`context_properties` in `bootstrap.py`):

| name in QML | object | what for |
|---|---|---|
| `dash` | `DashViewModel` (`backend/dash/viewmodels/dash.py`) | channel values (`values`), three slots and their modules, profiles and layouts, thresholds, night mode, gauge navigation level, the `buttonPressed` signal |
| `alarms` | `AlarmsViewModel` (`alarms.py`) | active sensor alarms, OK and alarm recall |
| `gps` | `GpsViewModel` (`gps.py`) | position and fix, for the map module |
| `menu` | `MenuViewModel` (`backend/menu/viewmodel.py`) | `menu.state`: a navigator snapshot to draw |
| `timing` | `TimingViewModel` (`backend/dash/viewmodels/timing.py`) | race strip: lap times, sector times, delta |
| `connectivity` | `ConnectivityViewModel` (`connectivity.py`) | Wi-Fi network name and bars, the Chronoracer link dot |
| `operatorMessages` | `OperatorMessagesViewModel` (`operator_messages.py`) | operator flags and messages: `fullscreen` and `strip` |

`connectivity` and `operatorMessages` are optional in `context_properties`: without them QML shows the dots off and no messages (the rendering tools run without them). In QML every read is guarded by `typeof name !== "undefined"`.

### `frontend/DashWindow.qml`

One window. The car panel is 1280×400 (`panelWidth`, `panelHeight`). All the content sits in an element `stage` of that size, which is scaled uniformly (`Math.min(window width / 1280, window height / 400)`) and centred; in the car the window is the panel, so the scale is 1, and in a window of another size the picture is fitted with the window colour around it. `stage` has `clip: true`: whatever slides in from outside the panel is cut off at its edge. The layers in `stage`:

- `DashView` (the gauges), visible when the screen on top is a driving mode or the layout editor; in a race it starts below the race strip, and when there is an operator strip, below that; in the editor it leaves 26 px at the bottom for hints;
- `OperatorStrip` (44 px above the gauges in drive and race, when there are messages other than full-screen);
- `RaceStrip` (52 px at the top, only in a race; reads `timing`);
- `MenuView` over the whole panel;
- the night mode layer (black, opacity 0.55, when `dash.nightMode`);
- `SplashScreen` on the very top.

### `DashView` and slot modules

`frontend/dash/DashView.qml` draws three slots (`GaugeSlot`, `Repeater` on `model: 3`), the edge glow of an alarm, the alarm bar, the badges of the alarms the bar is not showing, the connectivity dots (`connectivity`) and the full-screen operator message (`OperatorMessage`). The module in a slot is chosen by `dash.sectionModuleIds`; the module's QML file is taken from `dash.moduleRegistry`, that is from `backend/dash/modules.py`. Changing a module slides the new one in with a vertical motion.

| id | label | file in `frontend/dash/modules/` |
|---|---|---|
| 1 | Pojedynczy (single; an arc) | `SingleGauge.qml` |
| 2 | Pojedynczy (single; a large number) | `SingleGaugeV2.qml` |
| 3 | Dwa kanały (two channels) | `TwoSlot.qml` |
| 4 | Cztery kanały (four channels) | `FourGauges.qml` |
| 5 | Sześć kanałów (six channels) | `SixData.qml` |
| 6 | Opony (tires) | `TirePressure.qml` |
| 8 | Mapa (map) | `MapSlot.qml` |

Every module inherits from `ModuleBase.qml`: it gets `sectionIndex`, `moduleId`, `values` (`dash.values`, the module binds to it and does not poll) and reports its configuration through `dash.set_slot_config`. The module menu (the channel list) is drawn by the shared `ChannelPicker.qml`. Each module moves its own cursor on `dash.buttonPressed` (`Up`/`Down`, in some modules also `Left`/`Right`); `OK` and `Cancel` close the menu (`DashViewModel.handle_button`). A module with no channels to choose (Opony, Mapa) has no menu (`module_has_menu` in `backend/dash/modules.py`). The gauge colour is set by the modules themselves from the `warning` and `alarm` of the channel (from `dash.gaugeChannelsWith`).

Gauge navigation levels (`backend/dash/viewmodels/levels.py`): 1 normal view, 2 selected slot, 3 module menu. Levels 2 and 3 exist only in the layout editor (`set_editable(True)`).

### `MenuView`

`frontend/menu/MenuView.qml` reads `menu.state` and chooses a page by the `kind` field of the top screen (described in "Menu"). For the modes (`mode`) and the layout editor it draws the gauges with the `DashView` from `DashWindow`, and `MenuView` adds only what lies on top of them: the editor bar, dialogs and the toast.

## Inputs

The contract: `backend/inputs/base.py`. `InputSource` has `__init__(emit)`, `start()` and `stop()`; it turns what the driver pressed into **actions** and passes them to a single function `emit(action)`. The action dictionary (the only strings an input may send; `is_action` checks membership):

| action | meaning |
|---|---|
| `Up` `Down` `Left` `Right` `OK` `Cancel` `Menu` | buttons (`BUTTONS`) |
| `config:+1`, `config:-1` | next and previous gauge layout (wrapping around) |
| `config:<n>` | layout number `n` (from 0) |
| `text:<char>` | one typed character (one printable character that is not a space) |
| `text:space`, `text:backspace` | space and Backspace |

Inputs report what was typed, not what it means; the meaning is given by the screen router (`backend/menu/router.py`). `make_inputs` skips unknown names in `INPUTS` (with a warning) and rejects actions outside the dictionary before they go further.

| input (`config.INPUTS`) | file | behaviour |
|---|---|---|
| `keyboard` (default, car) | `keyboard.py` | reads kernel events from `/dev/input/by-id/*-event-kbd`, so it works regardless of window focus and requires membership in the `input` group; every connected keyboard has its own thread and its own Shift, Right Alt, CapsLock state; a new keyboard is found within a few seconds (scan every 2 s); auto-repeat neither types nor presses |
| `window` (desk) | `window.py` | a `QCoreApplication` event filter: keys pressed in the app window, on the GUI thread; the same key layout as in the car, other characters as `text:<char>` depending on the system keyboard layout |

The two are not enabled together on one device, because every key would be counted twice. The key map (as in `keyboard.py`): the arrows are `Up/Down/Left/Right` (keys 8/2/4/6 of the numeric keypad do nothing), Enter, KP Enter and KP 5 are `OK`, Esc and KP 0 are `Cancel`, Tab and KP + are `Menu`, KP 7 and KP 9 are `config:-1` and `config:+1`, letters and digits are `text:`; with Right Alt the Polish letters.

### How an action reaches a screen

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontFamily":"Helvetica, Arial","fontSize":"15px","primaryColor":"#f1f5f9","primaryTextColor":"#0f172a","primaryBorderColor":"#94a3b8","lineColor":"#64748b","clusterBkg":"#f8fafc","clusterBorder":"#cbd5e1","titleColor":"#334155","edgeLabelBackground":"#ffffff"}}}%%
flowchart TB
    KB["KeyboardInput<br/>one thread<br/>per keyboard"]
    WIN["WindowKeyInput<br/>event filter,<br/>GUI thread"]
    EMIT["emit(action)"]

    subgraph GUI["GUI thread"]
        VM["MenuViewModel.input(action)"]
        NAV["Navigator.handle(action)"]
        SCR["Screen.handle(action)<br/>the screen on top<br/>of the stack"]
    end

    KB & WIN --> EMIT
    EMIT -- "QMetaObject.invokeMethod(<br/>menu_vm, #quot;input#quot;, Qt.QueuedConnection)" --> VM
    VM --> NAV
    NAV -- "route(action,<br/>top.accepts_text)" --> SCR

    classDef def fill:#f1f5f9,stroke:#64748b,color:#0f172a
    classDef ui fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
    class KB,WIN,EMIT def
    class VM,NAV,SCR ui
```

`route()`: actions other than `text:*` pass unchanged; `text:*` is given only to a screen with an active text field (`accepts_text`). Elsewhere `text:backspace` turns into `Cancel`, the digits `text:1`…`text:8` into `config:0`…`config:7`, and the other letters are rejected, so during driving no character switches anything.

### When an action reaches the gauges

Only two screens pass actions to `DashPort.send` (that is, `DashViewModel.input_action`):

- `ModeScreen` (Jazda and Wyścig, drive and race): `Up`, `Down` and `config:*` always; `OK` and `Cancel` only when `ack_pending()`, that is when a sensor alarm or an operator message is waiting that covers the gauges and that OK/Cancel will hide; otherwise `Cancel` and `Menu` ask about ending the mode, and `OK` does nothing;
- `LayoutEditorScreen` (Ustawienia › Układy, Settings › Layouts): the keys go to the gauges, which edit themselves with their own slot menus, with the exceptions described in its docstring (among others `config:*` rejected, `Cancel` at rest saves and exits).

In `DashViewModel.input_action`, on the normal view (level 1) `Up` and `Down` change the layout (`config:-1`, `config:+1`), with one exception: `Down`, while an alarm is a badge, puts the badges back on the bar. `handle_button` first asks `consume_button` (the order from `button_takers`: the car alarm, then the operator messages); if someone ate the button, the modules do not see it; otherwise it emits `buttonPressed`, and `OK` in the editor selects a slot. No other menu screen touches the gauges.

## Menu

`backend/menu/` is a menu written in pure Python, without Qt (except `viewmodel.py`), so every screen can be tested with pytest.

- **`Screen`** (`screen.py`): `view()` returns a dictionary of page fields (only `str/int/float/bool/None/list/dict`), `hint()` the hint line, `handle(action)` the key handling (returns `True` when it did something), `on_enter`, `on_resume`, `on_leave`, `tick(now)`; `render()` adds `kind`, `title`, `hint`. Class attributes: `kind` (which QML page), `overlay` (drawn over the screen below, that is a dialog), `accepts_text`, `live` (the view changes by itself, so it is refreshed on every tick). A screen gets a `Nav` object in `self.nav`: `push`, `pop`, `replace`, `pop_to_root`, `remove`, `toast`.
- **`Navigator`** (`navigator.py`): the screen stack; the bottom one (the main menu) never goes away. `handle()` routes the action through `route()` to the top screen. After each operation (a key, a tick, a push from outside) it compares the new snapshot with the previous one and calls the listeners only when it differs, so screens do not report changes themselves. `snapshot()` returns `base` (the highest screen that is not an overlay), `overlay` (the overlay on top or `None`), `toast` and `crumbs` (the stack titles for the header). A toast lives `TOAST_SECS` = 2.5 s. An exception in a screen is logged and shows the toast "Coś poszło nie tak — szczegóły w app.log" (something went wrong, details in app.log); a screen whose `render()` throws an exception turns into a page with an error message. `tick()` redraws only a `live` screen or when a toast is due to expire. `close()` removes all screens from the top: this is how a running mode ends when the app closes.
- **`MenuViewModel`** (`viewmodel.py`): the only Qt element. It exposes `state` (the snapshot as a `QVariantMap`), the slot `input(action)` and every 250 ms (`tick_hz` = 4) calls `Navigator.tick()`.
- **Widgets** (`widgets.py`): `MenuScreen` (`MenuItem` entries), `ListScreen` (a table with a cursor: `Column`, `Row`, the detail panel `detail()`, the map `preview()`, `refresh()`), `TextEntryScreen` (a text field; letters from the keyboard or ↑↓ over `PICKER`), `ConfirmDialog` and `InfoDialog` (overlays), `ValueEditScreen` (numeric fields `ValueField`).
- **Formatting** (`formatting.py`): lap times (`1:42.31`, the running clock with tenths, never rounded up), delta (`−0.42`), duration, distance (`850 m`, `4,08 km`), date, Polish plurals (`plural`). A missing value is `—`.
- **Router** (`router.py`): `route(action, accepts_text)`, described above.

### From `view()` to the picture

`Screen.render()` → `Navigator.snapshot()` → `MenuViewModel.state` → `MenuView.qml`. `MenuView` loads with a `Loader` the page from `pageFile(kind)`:

| `kind` | QML page (`frontend/menu/`) | screens |
|---|---|---|
| `home` | `pages/HomePage.qml` | `HomeScreen` |
| `menu` | `pages/MenuPage.qml` | `MenuScreen`, `SettingsScreen`, `ServerRaceScreen` |
| `list` | `pages/ListPage.qml` (+ `pages/list/DataTable.qml`, `DetailPanel.qml`) | all `ListScreen` |
| `text` | `pages/TextEntryPage.qml` | `TextEntryScreen` |
| `value_edit` | `pages/ValuePage.qml` | `ValueEditScreen` |
| `track_detail` | `pages/TrackPage.qml` | `TrackDetailScreen` |
| `track_record` | `pages/RecordPage.qml` | `TrackRecordScreen` |
| `gate_editor` | `pages/GateEditorPage.qml` | `GateEditorScreen` |
| `layout_editor` | `pages/LayoutEditorBar.qml` (gauges: `DashView`) | `LayoutEditorScreen` |
| `mode` | no page (gauges: `DashView`) | `ModeScreen` |
| `confirm`, `message` (overlays) | `components/ConfirmDialog.qml`, `components/MessageDialog.qml` | `ConfirmDialog`, `InfoDialog` |
| other | `pages/UnknownPage.qml` | |

The page gets the dictionary as `page` and decides nothing; every key goes to Python. The maps (`menu/components/TrackMap.qml`) get a dictionary made in Python by `backend/menu/screens/maps.py` (projection to metres around the origin of the coordinate system, smoothing to 500 points), so they work without the internet and without tiles.

## Screens

`backend/menu/screens/`: the app screens built from menu widgets.

| class (file) | what it is |
|---|---|
| `HomeScreen` (`home.py`) | the main menu, six tiles: Jazda (drive), Wyścig (race), Tory (tracks), Samochód (car), Sesje (sessions), Ustawienia (settings), plus car, GPS and OBD state |
| `ModeScreen` (`modes.py`) | Jazda and Wyścig over the gauges; ending with a confirmation and a toast with a summary |
| `RaceTrackPickScreen` (`modes.py`) | choosing a track before a race, with a map |
| `TrackListScreen` (`tracks.py`) | the list of tracks, "nagraj nowy" (record new) |
| `TrackDetailScreen` (`tracks.py`) | one track: map, facts with its number of sessions, rename (also in its sessions), setting the lines again (only without sessions), delete (the question names its sessions) |
| `TrackRecordScreen` (`track_record.py`) | recording a track by driving it; the map grows live |
| `GateEditorScreen` (`track_record.py`) | setting the start/finish and up to four sector gates with the arrows |
| `CarListScreen` (`cars.py`) | choosing the car, saving and restarting the app; a side panel with the data source state |
| `SessionListScreen`, `SessionScreen`, `SessionDetailScreen` (`sessions.py`) | saved sessions; OK opens one session's menu (`SessionScreen`, a `MenuScreen` rebuilt after every action): "Okrążenia" (its laps), "Dodaj pliki CSV" / "Usuń pliki CSV" (`SessionExporter`) and "Usuń sesję", which deletes its files and then the session (`SessionRepository.delete`) |
| `SettingsScreen` (`settings.py`) | entries: profiles, layouts, thresholds, night mode, race server |
| `ProfilesScreen`, `LayoutsScreen` (`settings.py`) | driver profiles, layouts of the active profile |
| `LayoutEditorScreen` (`settings.py`) | one layout on gauges with editing enabled |
| `ChannelLimitsScreen` (`settings.py`) | the `warning` and `alarm` thresholds of channels (through `LimitsPort`) |
| `ServerRaceScreen` (`server_race.py`) | starting the race on Chronoracer and the server state |

`factory.py`: `AppDeps` is the dependency container (car, ports, repositories, timer, GPS, timing sink, recorder, session repository, session exporter, track sessions, car catalog, restarter, `gate_length_m` from `TRACK_GATE_LENGTH_M`, clock), `AppScreens` builds every screen with exactly what it needs: `home()`, `tile(id)` (tile → screen), `drive()`, `race_pick()`, `race(track)`, `tracks()`, `track_detail()`, `track_record()`, `new_track_editor()`, `track_regate()`, `cars()`, `sessions()`, `settings()`. Screens ask the factory for the next screen and do not know the rest of the services. Saving a new track: the gate editor, `build_track`, the question about the name (`TextEntryScreen`), `TrackRepository.save` with an id from `unique_id(name, reserved)` that no session points to.

## Driving modes

`backend/modes/`. `Mode` (`base.py`) has a life cycle: `begin()` records `started_at`, opens a session in `SessionManager` (`SessionInfo`) and calls `_start()`; `end()` calls `_stop()` and, in a `finally`, closes the session. Both are idempotent, so leaving the screen, the driver's "zakończ" (end) and closing the app can all call `end()` without harm. `result()` gives `ModeResult` (kind, duration, lap count, best).

| mode | `begin()` | `end()` |
|---|---|---|
| `DriveMode` (Jazda) | a `drive` session for the car, without timing | closing the session |
| `RaceMode` (Wyścig on a track) | a `race` session with a track; `GateLapTimer.arm(track, TimingSinks([BusTimingSink, _LapCount]))`; `timer.on_sample` attached to `GpsFeed`. Lap 1 starts at the first crossing of the start/finish line | detaching from `GpsFeed`, `disarm()` (publishes `event/timing_reset` with `track: None`), closing the session |

`ModeScreen.on_enter` turns off gauge editing and calls `begin()`, `on_leave` calls `end()`. The summary after ending (`summary_text`) counts the laps and the best time from `_LapCount`, which takes the best time from the timer (uncertain laps do not count).

## Tracks

`backend/tracks/`.

### Model (`model.py`)

`Track`: `id`, `name`, `start_finish` (`Gate`), `sectors` (sector gates in driving order), `centerline` (a closed loop from the start/finish, may be empty), `length_m`, `width_m`, `source`, `created_at`, `notes`. `Gate` is a segment `a`–`b` in degrees `(lat, lon)`; driving forward, `a` is on the driver's left hand, `b` on the right, and a crossing in the opposite direction does not count. There are gates + 1 sectors (`sector_count()`). Limits from `Track.validate()`:

| limit | value |
|---|---|
| sectors | at most 5 (`MAX_SECTORS`), that is 4 sector gates plus the start/finish |
| gate length | 3–200 m (`MIN_GATE_M`, `MAX_GATE_M`) |
| name | non-empty, at most 40 characters |
| `source` | `recorded`, `migrated`, or `imported` (a track copied in from a file by an earlier version of the app; nothing creates one now) |
| coordinates | latitude −90…90, longitude −180…180 |
| centre line points in the car | at most 1500 (`MAX_CENTERLINE_POINTS`) |

Helpers: `slugify` (name → ASCII identifier), `name_sort_key` (Polish alphabetical order), `RecordedTrace` (points and times of a recording), `TrackError` (a message in Polish for the driver). Contracts (`contracts.py`): `TrackRepository`, `TraceRecorder`.

### File format (`format.py`)

A track file is `electra-track` JSON in version 1 (UTF-8, a BOM character tolerated). The repository in the car stores the same format. An example from `tests/tracks/test_track_format.py` (`CONCEPT_EXAMPLE`):

```json
{
  "format": "electra-track", "version": 1,
  "id": "poznan", "name": "Tor Poznań",
  "startFinish": { "a": [52.41700, 16.81050], "b": [52.41720, 16.81090] },
  "sectors": [ { "a": [52.42010, 16.81500], "b": [52.42030, 16.81540] },
               { "a": [52.41850, 16.80320], "b": [52.41880, 16.80350] } ],
  "centerline": [[52.41710, 16.81070], [52.41760, 16.81150]],
  "lengthM": 4083,
  "widthM": 12
}
```

The test shows how the reader sees it: `source` = `imported` (the field is absent), `createdAt` = 0, `notes` empty, three sectors (two gates), and the `lengthM` from the file is **ignored** when there is a centre line: the length is computed from the line as a closed loop (`loop_length_m`), so for this example it is not 4083.

| field | type | required | meaning and constraints |
|---|---|---|---|
| `format` | text | yes | exactly `electra-track` |
| `version` | integer | yes | `1`; a higher version is rejected with a request to update the app |
| `name` | text | yes | track name (trimmed of whitespace, at most 40 characters) |
| `id` | text | no | identifier; when missing or empty, `slugify(name)` |
| `startFinish` | `{a, b}` | yes | the start/finish gate; a point is `[latitude, longitude]` |
| `sectors` | list of `{a, b}` | no | at most 4 gates, in driving order |
| `centerline` | list of points | no | at least 2 points (one is rejected), at most 20 000 |
| `lengthM` | number ≥ 0 | no | used only without a centre line; with a line it is always computed from it, to 0.1 m |
| `widthM` | number > 0 | no | track width |
| `source` | text | no | `recorded`, `imported`, `migrated`; any other value (and absence) gives `imported` |
| `createdAt` | number ≥ 0 | no | creation time (epoch seconds), 0 by default |
| `notes` | text | no | notes |

Other rules: the file is at most 5 MB; numbers must be finite (true and false are not numbers); `null` in an optional field means absent; unknown keys are ignored; every error is a `TrackFormatError` with a message in Polish, never a crash. Writing (`encode`) rounds the coordinates to 7 places and validates the track first, so a written file can always be read. `decode_info` reads only the list row (without the line and gates).

### Repository (`repository.py`)

`SqliteTrackRepository` keeps tracks in the SQLite file from `TRACK_PROFILES_DB` (by default `tracks/track_profiles.db`): the table `tracks` (`id`, `name`, `name_key` unique, `data` = an `electra-track` file, `created_at`, `updated_at`) and `meta`. Every call opens and closes its own connection. `save` validates, gives the name the next number (`Tor 2`, `Tor 3`…) when it is taken by another track, simplifies a centre line above 1500 points and returns the track as `get` will read it. `list` returns rows in Polish alphabetical order; an unreadable row is logged and skipped. `unique_id(base, reserved)` gives the first free identifier; the menu passes as `reserved` the track ids that sessions still point to (`TrackSessions.track_ids`), so a new track never inherits the sessions of a deleted one. The old table `track_profiles` (if the file has it) is migrated by the repository once, on first opening; such tracks have `source` `migrated` and may lack a centre line.

### Recording, and building a track from a recording (`recorder.py`)

`TrackRecorder` is a `GpsFeed` listener; between `start()` and `stop()` it collects the driven line (samples without a fix, repeated ones, ones going back in time, a step shorter than 0.5 m and a jump impossible to drive in that time (`plausible_step`) are skipped). A recording shorter than 200 m (`MIN_TRACE_M`) is not a track. `GateEditorScreen` sets on the recording the start/finish and up to four sector gates (marker step 1, 5, 25 or 100 m). `build_track(trace, start_s, sector_offsets_m, gate_length_m, name, track_id)`:

- the start/finish and the sector gates are perpendicular to the direction of travel at that place (`gate_across`), the gate length is `TRACK_GATE_LENGTH_M` (30 m by default);
- one lap is the stretch from the start line to its next forward crossing (searched from 50 m further on); when the recording does not return to the line, the loop runs to the end of the recording and on from its beginning back to the line;
- the sector gate offsets must increase, be at least 20 m from the previous gate and from the finish, at most 4;
- the centre line is the loop simplified with the Douglas–Peucker algorithm with a tolerance of 1 m, raised until there are at most 1500 points;
- `length_m` is the length of the closed line, rounded to 0.1 m; `source` = `recorded`.

"Ustaw linie od nowa" (set the lines again) on a saved track starts the same editor on its centre line; saving keeps the id, name, width, creation time, source and notes.

### Geometry (`geo.py`)

Pure stateless functions: `distance_m`, `LocalProjection` (an equirectangular projection around a point, `to_xy`/`to_latlon`; the scale error is of the order of centimetres on a track), `segment_intersection`, `cross`, `cumulative_lengths`, `polyline_length`, `simplify` and `simplify_to` (Douglas–Peucker, iterative), `simplify_latlon`, `point_at`, `direction_at`, `gate_across`, `project` (the nearest point of the line: arc length and distance).

## Lap timing

`backend/timing/`. Contracts (`base.py`): `LapTimer` (`armed`, `arm(track, sink)`, `disarm()`, `on_sample(sample)`), `TimingSink`, `LapResult` (number, time, sectors, `valid`, `certain`, the session best time, sample times).

### `GateLapTimer` (`gate_timer.py`)

Works on `GpsSample` from `GpsFeed`. The sample time (`GpsSample.t`) is the GPS time of week (`iTOW`) in seconds, every 40 ms between RaceBox frames regardless of Bluetooth delays; the adapter (`GpsSampleAdapter`) adds weeks after the `iTOW` wraps, and without `iTOW` uses monotonic time. The timer does not use wall-clock time.

- The step between two samples is a segment in flat track metres (a projection around the centre of the start/finish). A gate is crossed when the segment crosses it **forward**: `cross(b − a, move) > 0`. Reversing out of the pit across the line is not a lap.
- The crossing time is interpolated along the step (`t0 + k·dt`), so a 25 Hz receiver measures a lap to within a few milliseconds.
- Samples without a fix are skipped. A gap longer than `max_gap_s` (1.0 s, a constant) is not joined by a straight step; a shorter break is bridged with one straight step.
- A fix further away than the car can travel in that time (`backend/gps/motion.py`: 120 m/s plus 20 m of margin) is rejected. After 3 such in a row (`TRUST_AFTER_REJECTS`) the previous good fix is considered bad and the measurement goes on from the new one.
- The first crossing of the start/finish starts lap 1. The next one at least `GPS_MIN_LAP_TIME` (10 s) later ends it and starts the next; an earlier one is a bounce off the line.
- The same gate crossed again within `GPS_CROSSING_COOLDOWN` (15 s) of the last counted crossing is GPS jitter.
- A sector gate counts once per lap, after its start and only until a later gate of that lap has been crossed. A skipped gate leaves the sectors `None` and the lap `valid = False`, but the lap can still be the best.
- A lap is **uncertain** (`certain = False`, reported as invalid and never the best nor the delta reference) when the line may have been crossed in a gap (a straight step through the hole crosses the start/finish), a sector gate was crossed a second time in the same lap, or the lap covered more than 1.5 track lengths.
- Several gates in one step are taken in the order of crossing.
- `on_sample` runs on the GPS thread, `arm`/`disarm` on the GUI thread; one lock covers the state and the sink calls. The sinks run on the GPS thread with the lock held, so they must be fast and must not wait for the GUI.

### `LapProgress` and delta (`delta.py`)

For a track with a centre line the position is the projection of the car onto that line: the distance is track metres from the start/finish line (not metres driven), and the delta compares the current lap with the best one at the same place on the track. The search goes first in a window of 50 vertices around the last position, and when the car is further than 30 m from the line, over the whole line, but at most once per second of sample time. A jump by more track than the car can cover in the given time is rejected. A track without a centre line (after migration) gives only the distance from the sum of steps, without the lap fraction and delta. The trace of the best lap (distance → time) is the delta reference.

### Sinks

- `TimingSinks` (`base.py`) joins several sinks into one; a sink that throws an exception is logged and skipped.
- `BusTimingSink` (`bus_sink.py`) publishes on the bus:

| topic | data |
|---|---|
| `event/timing_reset` | `{track: name or None, sectors: n}`: arming (n sectors) and disarming (`None`, 0) |
| `event/lap_started` | `{lap_num, t}` (`t` in sample time) |
| `event/sector_crossed` | `{lap_num, sector, sector_time}` (sector from 1) |
| `event/lap_completed` | `{lap_num, lap_time, sectors, valid, certain, best_lap_time}` |
| `sensor/gps_lap_distance` | metres from the start/finish |
| `sensor/gps_track_progress` | lap fraction 0..1 (0 on a track without a centre line) |
| `sensor/gps_delta_best` | seconds relative to the best lap, only when known; progress is published at most 10 times a second |

- `TimingViewModel` (`backend/dash/viewmodels/timing.py`, context property `timing`) subscribes to `event/timing_reset`, `lap_started`, `sector_crossed`, `lap_completed` and `sensor/gps_delta_best`, moves them with a queued signal to the GUI thread and gives QML ready, formatted texts. The running lap clock ticks every 100 ms from the moment of the `lap_started` event; a new record is marked for 2 s. The sector fields have states: `done` (this sector of this lap), `current`, `previous` (the time from the previous lap, dimmed), `pending`.

## Sessions

`backend/sessions/`. Sessions and laps are saved by `DriveStore`, which always runs; the Sesje (sessions) screen reads them.

- `SessionManager` (`manager.py`) is the only place where a session starts and ends. A mode calls `begin(SessionInfo)` after entering and `end()` after leaving (or when the app closes). The manager passes this to every recorder; a recorder that throws an exception is logged and skipped, so as not to stop the rest nor keep the driver in the mode. `begin()` with a running session ends it first.
- The recorder contract (`contracts.py`): `SessionRecorder` has `begin(info)` and `end()`. On the recorder list in `bootstrap.py` there is `DriveStore` and, with `RAW_SAMPLE_LOG`, `RawSampleRecorder`.
- `SessionInfo` (`model.py`): kind (`drive` or `race`), car, track id and name. `LapRecord` and `SessionSummary` are read rows (`SessionSummary.has_values`: the session's sensor values were recorded); `best_lap()` picks the shortest `certain` lap.
- `SqliteSessionRepository` (`repository.py`) is the read side for the Sesje screen (`SessionListScreen`, `SessionDetailScreen`). Stateless: every call opens the `DRIVE_DB_PATH` file (by default `obd_logs/drives.db`) and closes it. `list()` and `laps()` open it in `mode=ro` mode; a missing file or a read error gives an empty list. Older files without the kind and track columns and without the laps table are read as drives without laps. `delete(id)` is the one write: it removes the session's rows from `drives`, `samples`, `raw_replies` and `laps` in one transaction (`delete_drives` in `drive_store.py`, which `tools/drive_export.py --prune-empty` uses too); the file does not shrink, SQLite reuses the pages. A deleted session's id goes to the next session, so its CSV files are deleted with it.
- `TrackSessions` (`contracts.py`): `count_on_track(id)`, `track_ids()`, `rename_track(id, name)`, implemented by `SqliteSessionRepository`. A session keeps its track's id and name in `drives`; the track screens count its sessions, rename them with the track, and reserve the ids of deleted tracks that still have sessions.
- `SessionExporter` (`contracts.py`) writes a saved session to files; `CsvSessionExporter` (`backend/recording/export.py`) is the one implementation. `export(id)` returns `{"laps": path}` when the session has laps and `{"values": path}` when its values were recorded, and writes `drive_<id>_laps.csv` and `drive_<id>_wide.csv` next to the database, each file whole or not at all; `exported()` gives the files on disk by session and `delete(id)` removes one session's files. `exported_files()` and `delete_exports()` find and delete exactly the files named `drive_<id>_<laps|wide|long|raw>.csv`.

`backend/recording/` (one paragraph): `DriveStore` writes to SQLite the sessions (`drives`) and the laps from `event/lap_completed` (`laps`), and with `DRIVE_STORE_ENABLED` (`values=True`) also the values from `sensor/` (`samples`, `channels`) and the raw replies from `obd/raw` (`raw_replies`), only during a session (in the app `trigger_topic=None`); it writes in batches through its own thread, an unchanged value at most once per `HEARTBEAT_SECS`, and pauses the values when out of space (sessions and laps are still kept). `RawSampleRecorder` (`RAW_SAMPLE_LOG`) writes every sample of a session to `obd_logs/sesja_<date>_<kind>.csv`. `LocalCsvLoggerService` (`CSV_LOG_ENABLED`) dumps every `CSV_LOG_PERIOD` s all the current channels from `StateStore` to `obd_logs/obd_full_log.csv`, independently of sessions.

## Sensor alarms

`backend/dash/sensor_alarms.py`, the class `SensorAlarms`, subscribes to `sensor/` on the bus.

- A channel whose value is at the `alarm` threshold or beyond it (direction `high`: `value >= alarm`, `low`: `value <= alarm`) gets one alarm record: `sensor_key`, `display_name`, `value`, `threshold`, `created_ts`, `acknowledged` (false for a new alarm), `held_until` and `seen` (the time of the last reading that kept it up). While the alarm lasts, `value`, `threshold` and `seen` are updated.
- The alarm holds until the value retreats past the threshold by 2 % of the threshold (at least 0.1): for `high` to a value below `threshold − hysteresis`, for `low` above `threshold + hysteresis`. This protects against flicker when a sensor sits on the threshold.
- The thresholds come from `ChannelRegistry.thresholds()`: only channels that are gauges (`gauge`), available in this car and having at least one threshold; from the record `alarm`, `alarmDirection` and `displayName` are used. A channel without an `alarm` threshold (or with a non-numeric one) never raises an alarm.
- The thresholds arrive through `update_profiles(...)`: once at startup from `bootstrap.py` and after every threshold change (`ChannelRegistry.set_limit` → `on_change` → `DashViewModel._on_limits_changed`). New thresholds judge the alarms that are up at once, by their last value, without waiting for a reading: an alarm stays only if the new threshold still covers its value (a changed threshold gets no hysteresis band), and a channel left without thresholds loses its alarm. They raise no alarm by themselves: that takes a reading.
- The class also says where the screen shows an alarm. A **waiting** alarm is on the bar until the driver's OK. An **acknowledged** one is a badge for as long as it lasts. A **held** one is a badge too: an alarm raised within 60 s (`_RETURN_HOLD_SECS`) of its value having come back is kept off the bar until those 60 s are over, so that a value swinging around its threshold does not slide the bar in again and again; then, still not acknowledged, it waits on the bar. Only a value that came back starts the 60 s, not new thresholds and not a silent channel.
- `active()` returns copies of the records, oldest first, each with `held` worked out for the moment of the call. `acknowledge(sensor_keys)` is the driver's OK: it marks the alarms of the given channels `acknowledged` and removes none, so an alarm lasts until its value comes back. `recall_all()` takes off both the marks and the holds: every alarm waits on the bar again. An alarm raised after the OK, on another channel or on the same one after it had cleared, is a new record: not acknowledged.
- A channel that stops reporting can never clear its alarm, so an acknowledged alarm is dropped once its channel has been silent for `sensor_stale_after(key)` (`backend/channels/stale.py`: 30 s, tire pressure 600 s), the same moment its gauge shows "—". An alarm the driver has not acknowledged stays until the OK, and the OK removes it when its channel is already silent.
- The `warning` threshold triggers nothing here; the gauges in the QML modules (`frontend/dash/modules`) are coloured by it.

`AlarmsViewModel(sensor_alarms)` (context property `alarms`) reads `SensorAlarms.active()` every 42 ms and gives QML `waitingAlarms` (the waiting ones), `badgeAlarms` (the acknowledged and the held ones), `hasWaitingAlarms` (an alarm is waiting for the OK) and `hasAlarms`; an alarm in these lists is `name`, `sensor_key`, `value`, `waiting`; `alarmsChanged` is emitted only when the list has changed. The driver's OK: `consume_button` eats `OK` and `Cancel` only when an alarm is waiting, and `acknowledge` calls `acknowledge(...)` with the channels of the waiting alarms it last read, so an alarm raised since that read stays new and a held one stays held. Recall: `Down` on the normal gauge view, while an alarm is a badge (`can_recall_alarms`), calls `recall_alarms` → `recall_all()`.

`frontend/dash/DashView.qml` shows each alarm in one place and decides nothing itself. The bar at the top steps through `alarms.waitingAlarms`. The badges at the bottom show `alarms.badgeAlarms`, also while the bar is up for a later alarm; that alarm joins them after the OK. The edge glow lasts as long as any alarm is active.

## State on disk

| path | what | in git |
|---|---|---|
| `state/driver_profiles.json` | driver profiles and their gauge layouts (`DriverManager`) | no |
| `state/car_limits.json` | thresholds changed by the driver, separately for each car (`CarProfile`) | no |
| `state/car_selection.json` | the selected car (`JsonCarSelection`) | no |
| `state/ui_settings.json` | night mode | no |
| `state/sensor_profiles.json` | a file with thresholds in the old format; if it lies in the directory, `migrate_sensor_profiles` moves the thresholds from it once into the `mx5_nc` entry in `car_limits.json` and renames it to `.migrated` | no |
| `tracks/track_profiles.db` | tracks (SQLite) | no (`*.db`) |
| `obd_logs/drives.db` | sessions and laps (`DriveStore`); with `DRIVE_STORE_ENABLED` also every value | no (`*.db`) |
| `obd_logs/obd_full_log.csv`, `obd_logs/sesja_*.csv` | the recordings of `LocalCsvLoggerService` and `RawSampleRecorder`, only when enabled | no (`obd_logs/*`) |
| `obd_logs/drive_<id>_laps.csv`, `obd_logs/drive_<id>_wide.csv` | a session's CSV files: Sesje › "Dodaj pliki CSV" (`CsvSessionExporter`) or `tools/drive_export.py`, which also writes `_long` and `_raw` | no (`obd_logs/*`) |
| `cars/*.json` | car profiles | yes |
| `app.log`, `app.log.1`, `app.log.2` | the app log, written and rotated by `start-dashboard.sh` | no (`*.log`, `app.log.*`) |
| `.env`, `backend/secrets_local.py`, `*.pem`, `*.key`, `mutants/` | local settings and secrets, a copy of the code for mutation tests | no |

The state directory is `config.STATE_DIR` (`state/` by default, relative to the repository directory or absolute). The files from `STATE_FILES` (`backend/app/state_dir.py`) and the copies `driver_profiles.json.pre-v*` and `driver_profiles.json.bak*` lying loose in the root directory are moved to `state/` at startup, never onto an existing file. The `driver_profiles.json` file has a format version (`PROFILE_VERSION` = 3); older ones are migrated on reading, and the copy from before the migration lands next to it as `driver_profiles.json.pre-v*`.

## Tests and tools

The tests live in `tests/<package>/` and follow the packages `backend/<package>/` folder for folder (`app`, `cars`, `channels`, `dash` with `dash/viewmodels`, `data_bus`, `data_sources` with `data_sources/sim`, `gps`, `inputs`, `kafka`, `menu` with `menu/screens`, `modes`, `recording`, `relay`, `sessions`, `timing`, `tracks`). In addition `tests/config/` (`config.py` and the launcher scripts), `tests/tools/` (the tools) and `tests/fixtures/` (data). Two tests guard the whole repository: `tests/test_import_layout.py` (every `backend` module is imported only as `backend.<...>`, nothing adds `backend/` to `sys.path`, the scripts from `tools/` run) and `tests/test_no_pit_wall.py` (checks that the modules and names indicated in it do not exist in the repository). `tests/conftest.py` sets `QT_QPA_PLATFORM=offscreen`, so the tests do not open windows.

```
./venv/bin/python -m pytest                          # all tests (pytest.ini: testpaths = tests)
./venv/bin/python -m pytest tests/timing             # one package
./venv/bin/ruff check .                              # linter (ruff.toml: E, F, W; line up to 120 characters)
OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES ./venv/bin/mutmut run     # mutation tests
./venv/bin/mutmut results                            # results (or: ./venv/bin/mutmut browse)
```

The mutation tests (`mutmut` 3, settings in the `[mutmut]` section of `setup.cfg`) run on a copy of the code in `mutants/` (outside git): `backend/` is mutated, and every worker process is forked from a server that has imported nothing (`process_isolation=forkserver`), because Qt does not survive a fork of a process that has already loaded it. The variable `OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES` is needed on macOS. One test (`test_nothing_loose_in_repo_root_except_code_and_config`) is disabled in the copy, because mutmut writes its own statistics file there.

Tools in `tools/` (each has a description in its docstring; the measurement tools for the car require stopping the app, because it holds the OBD adapter):

| tool | what for |
|---|---|
| `check_secret.py` | shows step by step how the car reads the Auth0 client secret from Secret Manager with the service account key (the same code as the app) |
| `did_watch.py` | reads in a loop the DIDs found by the full scan and logs value changes (read-only) |
| `drive_export.py` | lists the saved drives from `drives.db`, exports one to CSV (`--laps`, `--long`, `--raw`; wide by default) and deletes the exported files (`--delete-exports`) |
| `drive_record.py` | records the raw replies of the Corolla while driving for offline analysis |
| `full_scan.py` | a read-only survey of everything the Corolla answers on the OBD port |
| `kwp21_record.py` | reads the local IDs of the Toyota service 0x21 from selected modules to CSV |
| `make_menu_scenarios.py` | sample menu page states for building and testing QML (used by `tests/menu/test_menu_qml.py` and `render_menu.py`) |
| `obd_probe.py` | a read-only survey of a new car through the vLinker FS |
| `racebox_probe.py` | connects to the RaceBox over BLE and prints the 25 Hz stream |
| `render_menu.py` | renders a menu state to PNG off-screen (without hardware and without `bootstrap.py`) |
| `send_operator_message.py` | puts an operator record by hand on the Kafka `event` topic |
| `toyota_poll_probe.py` | runs `ToyotaPollService` on its own and prints what it publishes, and the actual cycle rate |
| `toyota_speed_bench.py` | where the time goes on one request and how often the car refreshes a value |
| `uds_scan.py` | finds the modules that answer physical requests (UDS 0x22 F190) |
| `walk_menu.py` | walks the real app through all screens off-screen and saves screenshots |
| `dash_pause.sh` | stops the launcher loop and the app to free the OBD adapter (`pause`), and lets it go again (`resume`) |
