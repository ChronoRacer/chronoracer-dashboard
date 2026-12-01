# How it works, in pictures

The short version of the app: where a number comes from, how it travels, and who uses it. Every section is one picture and a few plain sentences. The full detail is in [architecture.md](architecture.md) and [car-data.md](car-data.md).

> **Note:** the pictures are Mermaid diagrams. GitHub draws them by itself. In VS Code or Cursor the Markdown preview needs the extension "Markdown Preview Mermaid Support"; without it you see the code instead of the picture.

Colours mean the same thing in every picture:

| colour | what it is |
|---|---|
| grey | hardware in the car |
| blue | data sources (code that reads the hardware) |
| yellow | the bus |
| green | readers (code that uses the data) |
| purple | the screen |
| cyan | files on disk |
| red | the Chronoracer server |

## 1. The whole app in one picture

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontFamily":"Helvetica, Arial","fontSize":"15px","primaryColor":"#f1f5f9","primaryTextColor":"#0f172a","primaryBorderColor":"#94a3b8","lineColor":"#64748b","clusterBkg":"#f8fafc","clusterBorder":"#cbd5e1","titleColor":"#334155","edgeLabelBackground":"#ffffff"}}}%%
flowchart TB
    subgraph CAR["In the car"]
        OBD["OBD port"]
        GPSH["RaceBox GPS"]
        TIRE["Tire sensors"]
    end

    subgraph SRC["Data sources · one thread each"]
        TP["ToyotaPollService"]
        RB["RaceBoxService"]
        TPMS["TPMSService"]
    end

    BUS{{"TelemetryBus"}}

    subgraph READ["Readers"]
        SS["StateStore<br/>last values"]
        AL["SensorAlarms<br/>too hot? too low?"]
        LAP["Lap timing"]
        REC["Recording"]
        KAF["Kafka uplink"]
    end

    SCREEN["Screen<br/>gauges · alarms · lap times"]
    DISK[("Files on disk")]
    SERVER(["Chronoracer server"])

    OBD -- "USB" --> TP
    GPSH -- "Bluetooth" --> RB
    TIRE -- "radio" --> TPMS
    TP & RB & TPMS --> BUS
    BUS --> SS & AL & LAP & REC & KAF
    SS & AL & LAP --> SCREEN
    REC --> DISK
    KAF --> SERVER

    classDef hw fill:#e2e8f0,stroke:#64748b,color:#0f172a
    classDef src fill:#dbeafe,stroke:#3b82f6,color:#1e3a8a
    classDef bus fill:#fde68a,stroke:#d97706,color:#78350f,stroke-width:2px
    classDef read fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef ui fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
    classDef disk fill:#cffafe,stroke:#0891b2,color:#164e63
    classDef cloud fill:#ffe4e6,stroke:#e11d48,color:#881337
    class OBD,GPSH,TIRE hw
    class TP,RB,TPMS src
    class BUS bus
    class SS,AL,LAP,REC,KAF read
    class SCREEN ui
    class DISK disk
    class SERVER cloud
```

- A **data source** reads one piece of hardware and puts every reading on the bus.
- A **reader** listens to the bus and does one job with the readings.
- Sources and readers never talk to each other. They only know the bus.

Sessions and their laps are always saved. Recording of values and the Kafka uplink are off until you turn them on in Ustawienia › Opcje aplikacji (`DRIVE_STORE_ENABLED`, `KAFKA_ENABLED`).

## 2. Getting data out of the car

The Corolla does not send its data by itself. The app has to ask for every value, one question at a time.

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontFamily":"Helvetica, Arial","fontSize":"15px","actorBkg":"#dbeafe","actorBorder":"#3b82f6","actorTextColor":"#1e3a8a","actorLineColor":"#94a3b8","signalColor":"#475569","signalTextColor":"#0f172a","labelBoxBkgColor":"#fde68a","labelBoxBorderColor":"#d97706","labelTextColor":"#78350f","loopTextColor":"#78350f","noteBkgColor":"#fef9c3","noteBorderColor":"#eab308","noteTextColor":"#422006"}}}%%
sequenceDiagram
    participant S as ToyotaPollService
    participant A as vLinker adapter
    participant C as Car computer
    participant B as TelemetryBus

    rect rgb(248, 250, 252)
    loop about 6 rounds every second
        Note over S,C: 7 fast questions: steering, brakes, wheels,<br/>g-forces, pedal, speed, rpm
        S->>A: 010C  (what is the rpm?)
        A->>C: question on the CAN wire
        C-->>A: answer
        A-->>S: 32 00
        Note over S: turns the bytes<br/>into a number: 3200
        S->>B: publish  sensor/rpm = 3200
        Note over S,C: then 1 slow question, a different one each round:<br/>oil temp, coolant, fuel, battery...
    end
    end
```

- **Fast questions** are what the driver's hands and feet do. They are asked in every round.
- **Slow questions** are things that change slowly. One is asked per round, so each comes back about every 3 seconds and never holds up the fast ones.

The other sources do not ask. They listen:

| source | hardware | how the data arrives | how often |
|---|---|---|---|
| `ToyotaPollService` | OBD port, through a vLinker USB adapter | asks, waits for the answer | about 6 rounds a second |
| `RaceBoxService` | RaceBox Mini GPS | the GPS sends it over Bluetooth | 25 times a second |
| `TPMSService` | tire pressure sensors | the sensors send it by 433 MHz radio | every few minutes |
| `SimService` | none | makes up numbers, for testing at a desk | like the real ones |

Which sources run is written in the car's file, `cars/<car>.json`. One channel has one owner: if two sources offer the same channel, the first one in the file wins.

## 3. The bus

The bus is a post office inside the app. A source hands it a topic and a value. The bus passes it to everyone who asked for that topic. It keeps nothing.

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontFamily":"Helvetica, Arial","fontSize":"15px","primaryColor":"#f1f5f9","primaryTextColor":"#0f172a","primaryBorderColor":"#94a3b8","lineColor":"#64748b","clusterBkg":"#f8fafc","clusterBorder":"#cbd5e1","titleColor":"#334155","edgeLabelBackground":"#ffffff"}}}%%
flowchart LR
    PUB["ToyotaPollService<br/>publish · sensor/rpm = 3200"]
    BUS{{"TelemetryBus<br/>who asked for this topic?"}}

    subgraph NO["Asked for something else · not called"]
        direction TB
        GF["GpsFeed<br/>wants event/gps_sample"]
        OM["Lap times on screen<br/>wants event/lap_started"]
    end

    subgraph YES["Asked for sensor/… · called right away"]
        direction TB
        SS["StateStore"]
        AL["SensorAlarms"]
        KAF["Kafka uplink"]
        DS["DriveStore"]
    end

    PUB --> BUS
    BUS -.-x GF & OM
    BUS --> SS & AL & KAF & DS

    classDef src fill:#dbeafe,stroke:#3b82f6,color:#1e3a8a
    classDef bus fill:#fde68a,stroke:#d97706,color:#78350f,stroke-width:2px
    classDef read fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef off fill:#f1f5f9,stroke:#cbd5e1,color:#94a3b8,stroke-dasharray:4 3
    class PUB src
    class BUS bus
    class SS,AL,KAF,DS read
    class GF,OM off
```

There are three kinds of topic:

| topic | carries | example |
|---|---|---|
| `sensor/<key>` | one number | `sensor/rpm = 3200` |
| `event/<type>` | something that happened | `event/lap_completed` |
| `obd/raw` | the car's raw answer, kept for later | `{module, request, hex}` |

Two rules:

- The bus delivers **at once**, inside the source's own thread. So a reader must be quick.
- A reader with slow work (writing to disk, sending to the server) only drops the reading in its own queue and does the work in its own thread.

## 4. From the bus to a gauge

The bus forgets a reading as soon as it has delivered it. `StateStore` is the reader that remembers.

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontFamily":"Helvetica, Arial","fontSize":"15px","primaryColor":"#f1f5f9","primaryTextColor":"#0f172a","primaryBorderColor":"#94a3b8","lineColor":"#64748b","clusterBkg":"#f8fafc","clusterBorder":"#cbd5e1","titleColor":"#334155","edgeLabelBackground":"#ffffff"}}}%%
flowchart TB
    BUS{{"TelemetryBus"}}
    SS["StateStore<br/>rpm = 3200, 0.1 s ago<br/>oil_temp = 97, 2 s ago"]
    VM["DashViewModel<br/>looks 24 times a second"]
    Q{"Is the reading<br/>fresh?"}
    G["Gauge shows 3200"]
    D["Gauge shows —"]

    BUS -- "every sensor/… reading" --> SS
    SS -- "last values" --> VM
    VM --> Q
    Q -- "yes" --> G
    Q -- "no, older than 30 s" --> D

    classDef bus fill:#fde68a,stroke:#d97706,color:#78350f,stroke-width:2px
    classDef read fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef ui fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
    classDef off fill:#f1f5f9,stroke:#cbd5e1,color:#64748b,stroke-dasharray:4 3
    class BUS bus
    class SS read
    class VM,Q,G ui
    class D off
```

- `StateStore` keeps the **last value** of every channel and **when** it came.
- The screen does not redraw on every reading. It looks at `StateStore` on a timer, every 42 ms.
- A channel that went silent shows "—" instead of an old number. Tire sensors get 10 minutes, because they send rarely.

## 5. Channels: the dictionary

On the bus a reading is only a name and a number: `oil_temp = 97`. The `channels` package says what the name means.

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontFamily":"Helvetica, Arial","fontSize":"15px","primaryColor":"#f1f5f9","primaryTextColor":"#0f172a","primaryBorderColor":"#94a3b8","lineColor":"#64748b","clusterBkg":"#f8fafc","clusterBorder":"#cbd5e1","titleColor":"#334155","edgeLabelBackground":"#ffffff"}}}%%
flowchart LR
    subgraph IN["Three things it puts together"]
        direction TB
        DEF["definitions.py<br/>what a channel is<br/>Oil Temp · °C · scale 40–140"]
        CARF[("cars/corolla_hev.json<br/>this car's limits<br/>warning 120 · alarm 130")]
        AV["Running sources<br/>what this car really has"]
    end

    REG{{"ChannelRegistry<br/>one list for everybody"}}

    subgraph OUT["Who asks it"]
        direction TB
        MENU["Gauge menu<br/>which channels can I show?"]
        AL["SensorAlarms<br/>when do I warn?"]
        DS["DriveStore<br/>label and unit for the recording"]
        LIM["Settings · alarm limits<br/>the driver reads and changes them"]
    end

    DEF & CARF & AV --> REG
    REG --> MENU & AL & DS
    REG <--> LIM

    classDef def fill:#f1f5f9,stroke:#64748b,color:#0f172a
    classDef src fill:#dbeafe,stroke:#3b82f6,color:#1e3a8a
    classDef disk fill:#cffafe,stroke:#0891b2,color:#164e63
    classDef bus fill:#fde68a,stroke:#d97706,color:#78350f,stroke-width:2px
    classDef read fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef ui fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
    class DEF def
    class AV src
    class CARF disk
    class REG bus
    class AL,DS read
    class MENU,LIM ui
```

- **Definitions** describe every channel once: name, unit, scale. They hold no limits.
- **Limits** belong to the car, because 120 °C of oil is fine in one engine and too much in another.
- **Running sources** tell which channels this car really has, so the menu offers only those.

No reading ever passes through `channels`. It is a dictionary, not a pipe. The Kafka uplink also looks in the definitions, for the name a channel has on the server.

## 6. Drive, race and sessions

Nothing is recorded until the driver enters a mode.

```mermaid
%%{init: {"theme":"base","sequence":{"width":120,"actorMargin":25},"themeVariables":{"fontFamily":"Helvetica, Arial","fontSize":"15px","actorBkg":"#ede9fe","actorBorder":"#7c3aed","actorTextColor":"#4c1d95","actorLineColor":"#94a3b8","signalColor":"#475569","signalTextColor":"#0f172a","noteBkgColor":"#fef9c3","noteBorderColor":"#eab308","noteTextColor":"#422006"}}}%%
sequenceDiagram
    participant D as Driver
    participant M as Menu
    participant R as RaceMode
    participant T as Lap timer
    participant S as SessionManager

    rect rgb(245, 243, 255)
    Note over D,M: 1 · Pick a track
    D->>M: Wyścig
    M-->>D: list of saved tracks
    D->>M: OK on a track
    end

    rect rgb(240, 253, 244)
    Note over D,S: 2 · The race runs
    M->>R: begin
    R->>S: begin session
    Note over S: tells every<br/>recorder to start
    R->>T: arm with this track's gates
    Note over R,S: driving: readings recorded, laps timed
    end

    rect rgb(236, 254, 255)
    Note over D,S: 3 · The race ends
    D->>M: ESC, then confirm
    M->>R: end
    R->>T: disarm
    R->>S: end session
    Note over S: tells every<br/>recorder to stop
    M-->>D: Zapisano wyścig · 12 okrążeń
    end
```

- A **mode** is what is happening now: Jazda (drive) or Wyścig (race). It ends when you leave the screen.
- A **session** is the recording a mode leaves behind. It stays on disk, and the Sesje screen reads it later.
- **Jazda** is the same thing with no track and no lap timer: step 1 is skipped.
- `SessionManager` starts and stops every recorder together, so they agree on what one session is.
- A track cannot be changed during a race. End the race and start again.

A session and its laps are always saved to disk. "Zapis danych z czujników" (`DRIVE_STORE_ENABLED`) adds every value to the same file.

## 7. Lap timing

Lap timing is the one reader that also writes back to the bus.

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontFamily":"Helvetica, Arial","fontSize":"15px","primaryColor":"#f1f5f9","primaryTextColor":"#0f172a","primaryBorderColor":"#94a3b8","lineColor":"#64748b","clusterBkg":"#f8fafc","clusterBorder":"#cbd5e1","titleColor":"#334155","edgeLabelBackground":"#ffffff"}}}%%
flowchart TB
    RB["RaceBoxService"]
    BUS{{"TelemetryBus"}}
    GF["GpsFeed"]
    LT["GateLapTimer<br/>did the car cross a gate?"]
    SINK["BusTimingSink"]
    TV["Lap times on screen"]
    DS[("DriveStore<br/>laps of the session")]

    RB -- "position, 25 times a second" --> BUS
    BUS -- "event/gps_sample" --> GF
    GF --> LT
    LT -- "lap or sector done" --> SINK
    SINK -- "event/lap_completed<br/>sensor/gps_delta_best" --> BUS
    BUS -- "lap results" --> TV & DS

    classDef src fill:#dbeafe,stroke:#3b82f6,color:#1e3a8a
    classDef bus fill:#fde68a,stroke:#d97706,color:#78350f,stroke-width:2px
    classDef read fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef ui fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
    classDef disk fill:#cffafe,stroke:#0891b2,color:#164e63
    class RB src
    class BUS bus
    class GF,LT,SINK read
    class TV ui
    class DS disk
```

- A track is a start/finish line plus up to four sector lines. Each line is a **gate**.
- The timer watches GPS positions and notices when the car crosses a gate.
- The results go back onto the same bus. The screen and the recording pick them up from there.
- It runs only in a race.

## 8. What happens at startup

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontFamily":"Helvetica, Arial","fontSize":"15px","primaryColor":"#f1f5f9","primaryTextColor":"#0f172a","primaryBorderColor":"#94a3b8","lineColor":"#64748b","clusterBkg":"#f8fafc","clusterBorder":"#cbd5e1","titleColor":"#334155","edgeLabelBackground":"#ffffff"}}}%%
flowchart TB
    A["1 · Bus, StateStore, alarms"]
    B["2 · Kafka uplink<br/>if it is turned on"]
    C["3 · Choose the car"]
    D["4 · Start its data sources"]
    E["5 · ChannelRegistry<br/>alarms get their limits"]
    F["6 · Recorders<br/>if they are turned on"]
    G["7 · Gauges and menu"]
    H["8 · Window opens<br/>on the main menu"]

    A --> B --> C --> D --> E --> F --> G --> H

    classDef bus fill:#fde68a,stroke:#d97706,color:#78350f,stroke-width:2px
    classDef src fill:#dbeafe,stroke:#3b82f6,color:#1e3a8a
    classDef read fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef ui fill:#ede9fe,stroke:#7c3aed,color:#4c1d95
    classDef disk fill:#cffafe,stroke:#0891b2,color:#164e63
    class A,E bus
    class C disk
    class D src
    class B,F read
    class G,H ui
```

All of it is in `backend/app/bootstrap.py`. The order matters in one place: the sources start before the registry is built, because the registry needs to know which channels the car really has.

## 9. What is saved in the databases

The app keeps two SQLite files. Sessions are in `obd_logs/drives.db`, tracks are in `tracks/track_profiles.db`.

```mermaid
%%{init: {"theme":"base","themeVariables":{"fontFamily":"Helvetica, Arial","fontSize":"15px","primaryColor":"#dcfce7","primaryTextColor":"#0f172a","primaryBorderColor":"#16a34a","lineColor":"#64748b","tertiaryColor":"#ffffff","attributeBackgroundColorOdd":"#ffffff","attributeBackgroundColorEven":"#f1f5f9"}}}%%
erDiagram
    drives ||--o{ laps : "has laps"
    drives ||--o{ samples : "has readings"
    drives ||--o{ raw_replies : "has raw answers"
    channels ||--o{ samples : "names"
    tracks ||..o{ drives : "raced on"

    drives {
        INTEGER id PK
        TEXT car "car profile id"
        REAL started_at
        REAL ended_at "empty while it runs"
        TEXT kind "drive or race"
        TEXT track_id "race only"
        TEXT track_name "race only"
    }
    laps {
        INTEGER drive_id FK
        INTEGER lap_num
        REAL lap_time "seconds"
        TEXT sectors "list of sector times"
        INTEGER valid
        REAL ended_at
        INTEGER certain "0 when a line crossing is in doubt"
    }
    samples {
        INTEGER drive_id FK
        REAL ts "time of the reading"
        TEXT key "channel, like rpm"
        REAL value
    }
    raw_replies {
        INTEGER drive_id FK
        REAL ts
        TEXT module "which car computer"
        TEXT request
        TEXT hex "the answer, untouched"
    }
    channels {
        TEXT key PK
        TEXT label
        TEXT unit
        TEXT source
    }
    tracks {
        TEXT id PK
        TEXT name
        TEXT name_key UK
        TEXT data "the whole track as one JSON text"
        REAL created_at
        REAL updated_at
    }
```

- One row in `drives` is one session. Everything else in that file hangs on it by `drive_id`.
- `laps` is filled in a race. `samples`, `raw_replies` and `channels` are filled only with `DRIVE_STORE_ENABLED=1`.
- `samples` is the big one: one row per reading, so `rpm` alone adds several rows a second.
- A session remembers its track by id and by name. The track lives in the other file, so SQLite does not enforce the link (the dashed line); the app keeps it: renaming a track renames its sessions, a track with sessions keeps its lines, and a new track never takes the id of a deleted track that still has sessions. Deleting a track leaves its sessions, with its last name.
- The other links are not enforced by SQLite either. Deleting a session (Sesje › Usuń sesję) removes its rows from all four tables at once.

The tracks file also has a small `meta` table (key, value) for the app's own notes, and may still hold the old `track_profiles` table from before the current track format.

## Where the code is

| picture | package |
|---|---|
| data sources | `backend/data_sources/`, chosen by `backend/cars/sources.py` |
| the bus, `StateStore` | `backend/data_bus/` |
| channels | `backend/channels/` |
| gauges, alarms | `backend/dash/` |
| modes | `backend/modes/`, screens in `backend/menu/screens/modes.py` |
| sessions | `backend/sessions/`, written by `backend/recording/` |
| tracks, lap timing | `backend/tracks/`, `backend/timing/`, `backend/gps/` |
| the databases | `backend/recording/drive_store.py`, `backend/tracks/repository.py` |
| sending to the server | `backend/kafka/` |
