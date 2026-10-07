# Electra Racing — Server ↔ Car (car-95) Integration

Everything the server app needs to **control** and **read** the car dashboard
over MQTT. This is the live contract implemented in
`backend/mqtt/mqtt_service.py`.

---

## 1. Connection

- **Broker:** `23.88.63.245:1883` (plain MQTT, no TLS)
- **Protocol:** MQTT 3.1.1 / 5, QoS **1**
- **Auth:** the server uses **its own** broker credentials (the car publishes
  with a separate publish-only `ingest` account — do not reuse it server-side).
- **carKey:** `car-95`

### Topics (per car, `<carKey>` = `car-95`)

- `electra/racing/car-95/telemetry` — **car → server** — live sensor frames (~4 Hz)
- `electra/racing/car-95/comm` — **car → server** — status heartbeat, sensor definitions, driver messages, command acks
- `electra/racing/car-95/command` — **server → car** — all control commands (below)

The server **subscribes** to `telemetry` + `comm` and **publishes** to `command`.

---

## 2. Commands: server → car

Publish to `electra/racing/car-95/command`, QoS 1. Envelope:

```json
{ "type": "<command>", "body": <command-specific>, "id": "<optional>" }
```

- `type` is case-insensitive.
- `id` (optional): if present, the car echoes an **ack** back on `…/comm`
  (`{ "type": "ack", "ackId": "<id>", "ok": true }`) — see §3.
- Unknown `type` is logged and ignored (acked with `"ok": false, "reason": "unknown"`).

Every `type` below is a **control** in the car's registry (`backend/controls/controls.py`).
The car applies a pit-wall command through exactly the same path as the same
change made on the car itself (validation, policy, delivery). Two generic forms
reach any control by name, including ones added later without a new command type:

```json
{ "type": "set", "key": "<control>", "value": <value>, "id": "<optional>" }
{ "type": "do",  "action": "<control>", "args": <value>, "id": "<optional>" }
```

The fields may also sit inside `body`. Example: `{ "type": "set", "key": "layout", "value": 2 }`
switches the active driver profile to its third layout. `layout` takes a 0-based index
(number) or a step as text: `"+1"`, `"-1"`, `"next"`, `"prev"`. It is refused with
`"reason": "busy"` while a menu is open on the dash, and with `"invalid"` for a layout the
profile doesn't have; the layout actually shown is then reported (§4.5).

Which controls the pit wall may use is set on the car in `controls_policy.json`
(`"remote": false` refuses a control). The list of controls, with their value schema and
policy, is sent in the definitions message (§4.3, `controls`). Remote commands are
rate-limited to 20/s (burst 40) — except `flag`, `box_now` and `message`, which are never
limited — and screen-heavy ones need a gap between two commands (`layout` 0.5 s,
`driver_profile` 1 s, `save_layout` 1 s, `night` 0.5 s, `view` 0.2 s). Excess commands are
dropped with `"reason": "rate_limited"`.

### 2.1 `flag` — race flag (full-screen)

`body` = one of: `green`, `yellow`, `red`, `blue`, `white`, `fcy`
(full-course yellow → safety styling), `safety_car`.

```json
{ "type": "flag", "body": "yellow" }
```
Renders full-screen as e.g. **"YELLOW FLAG"**. Auto-dismisses after 30 s, or on
driver OK, or when a new flag replaces it. Unknown flag bodies are ignored.

### 2.2 `box_now` — pit call (full-screen)

`body` = optional text (defaults to `"BOX NOW"`).

```json
{ "type": "box_now", "body": "BOX THIS LAP" }
```
Full-screen pit-styled overlay showing the text.

### 2.3 `message` (aliases `text`, `msg`) — free-text full-screen

`body` = the text to display. Shows **full-screen with the text as the
headline** — NOT labelled as a flag. Use this for anything important.

```json
{ "type": "message", "body": "BOX IN 3 LAPS" }
```

### 2.4 `position` — race position in class

`body` = an int, numeric string, or `{ "positionInClass": N }` /
`{ "position": N }`.

```json
{ "type": "position", "body": 4 }
```
Shown in the centre race-info module. Decays after `POSITION_DECAY_SECS` (60 s)
if not refreshed — **resend periodically** to keep it shown.

### 2.5 `race_time` — race clock (server-authoritative)

Drives the dash race-time counter. Once received, the dash shows **this** value
(not its local timer) and **extrapolates between updates**, re-syncing on each
message.

`body` (count-up elapsed time, displayed `HH:MM:SS`) — any of:
- `{ "elapsedMs": <int>, "running": <bool> }` — elapsed in **ms** (e.g. `{"elapsedMs":125000,"running":true}`)
- `{ "elapsed": <s>, "running": <bool> }` — elapsed in **seconds** (e.g. `{"elapsed":125}`)
- `{ "seconds": <s>, "running": <bool> }` — same as `elapsed`
- `{ "reset": true }` — set to `00:00:00`
- bare number (`125` / `"125"`) — elapsed **seconds**, running

- `running` (default `true`): `true` = ticks up between updates; `false` =
  frozen at the sent value (stoppage / race over).
- `elapsedMs` wins if both present.
- **Cadence:** send ~1×/sec (car extrapolates, so no high rate needed); send
  immediately on start / pause / reset. If you stop sending while
  `running:true`, the dash keeps counting from the last value.
- **First `race_time` message takes over** the dash clock from the local timer.
  Releasing control back to the car's own timer is **not** yet implemented (ask
  for a `{ "release": true }` body if needed).

```json
{ "type": "race_time", "body": { "elapsedMs": 0, "running": true } }
```

### 2.6 `profile` — switch driver profile / layout

`body` = profile name (string) or `{ "profile"|"name": "<name>", "config": <int> }`.

```json
{ "type": "profile", "body": { "profile": "KUBA", "config": 0 } }
```
Unknown profile = no-op. Valid names are published back in telemetry
(`extra.available_profiles`).

### 2.7 `button` — remote dash control

Inject a physical button press (navigate menus, ACK overlays, open settings…).
`body` = button name (string) or `{ "key"|"button"|"name": "<name>" }`.

Canonical names (aliases accepted): **Left, Right, Up, Down, OK, Cancel, Menu**
— accepts `enter`/`select`→OK, `back`/`esc`/`escape`→Cancel,
`arrow_up`/`arrow_down`→Up/Down.

```json
{ "type": "button", "body": "OK" }
```

Since 2026-10-07 (branch `feature/menu-glowne`) a remote press goes to the same place as the
car's own keys: the screen on top of the car's main menu (`backend/shell/`). On the menu it
navigates; in a drive or race mode it only switches layouts (Up/Down), acknowledges an alarm or
flag (OK/Cancel while one is shown) or asks the driver whether to end the mode (Cancel with
nothing to acknowledge, Menu) — it never edits gauges there. What is on screen is mirrored in
`display_state.ui.shell` (§4.6).

### 2.8 `target_lap` — target/reference lap time

Sets the **target lap time** shown on the driver dash (middle module, where the
current-lap readout used to be). Use it to push the crew's goal lap or a
reference/benchmark time the driver should aim for.

`body` accepts any of:
- a **number** = seconds (float), e.g. `105.3`
- a **`"M:SS.t"` string**, e.g. `"1:45.3"` (also plain `"105.3"`)
- an **object**: `{ "seconds": 105.3 }`, `{ "ms": 105300 }`, or `{ "time": "1:45.3" }`

```json
{ "type": "target_lap", "body": 105.3 }
{ "type": "target_lap", "body": "1:45.3" }
{ "type": "target_lap", "body": { "seconds": 105.3 } }
```

**Semantics & expectations:**
- The dash renders lap times as `M:SS.mmm` (milliseconds). Send `0` to blank it → `—:—.———`.
- Persisted on the car (`race_config.json`), so it survives a restart. Still,
  the server should treat itself as the source of truth and re-send on (re)connect
  and whenever it changes (the car announces `status: online` on `…/comm`).
- One value at a time (the latest wins). No ack unless you include an `id`
  (then you get the standard `ack` on `…/comm`, see §3).

### 2.9 `best_lap` — best (fastest achieved) lap time

Fastest lap achieved, shown next to TARGET in the middle module. **Identical body
formats** to `target_lap` (number seconds, `"M:SS.t"`, or `{seconds|ms|time}`).

```json
{ "type": "best_lap", "body": "1:57.723" }
```

### 2.10 `gap` — gap to the car ahead in class

Time gap (seconds) to the car in the position **ahead of us in class**, shown at
the bottom of the middle module. The dash labels it using our current position
(e.g. `GAP TO P3` when we are P4 — set position via §2.4), so send the gap that
matches the car directly ahead. Body accepts the same formats (a number of
seconds is easiest, e.g. `33.287`; also `"SS.mmm"`, `"M:SS.t"`, `{seconds|ms|time}`).

```json
{ "type": "gap", "body": 33.287 }
```
Send `0` to blank it (`—`). Rendered as `+SS.mmm` (or `+M:SS.mmm` past a minute).

### 2.12 `limit` — a channel's alarm thresholds for this car

```json
{"type": "set", "name": "limit", "value": {"key": "coolant_temp", "warning": 105, "alarm": 113}, "id": "c9"}
```
`warning` / `alarm` may be `null` (no alarm on that side). Unknown `key` → ack
`"reason": "invalid"`. Stored on the car per car profile (`car_limits.json`); the car
re-sends its definitions (§4.3) right after. The driver can change the same values on
the car's settings screen.

### 2.11 `stint_start` / `stint_correction` / `stint_reset` — stint clock control

The **stint clock** (bottom of the middle module) counts **up** from a start
moment, anchored to the car's wall clock (persisted, survives a restart). Control
it from the server:

- `stint_start` — body ignored — start the stint now; counts up from this instant.
- `stint_correction` — body = signed seconds (`2160`), `"±M:SS"` (`"36:00"`, `"-1:30"`), or `{ "adjust": <signed> }` — sets an **absolute** correction offset added to the elapsed time; `{adjust:N}` nudges the current offset by N.
- `stint_reset` — body ignored — clear the stint back to `0:00:00` (offset wiped).
- `stint_set` — body = `"M:SS"` or seconds (e.g. `"36:00"` / `2160`) — set the stint to read **exactly** this value right now (absolute). Simplest way to make the dash match a known stint time without computing an offset.

The car also **mirrors the live stint elapsed back** to the server as
`extra.display_stint` (seconds, ~1 Hz) in every telemetry frame — an on-car
readout you can show next to your own stint clock, and use to reconcile the two.

```json
{ "type": "stint_start" }
{ "type": "stint_correction", "body": "36:00" }      // stint reads elapsed + 36:00
{ "type": "stint_correction", "body": { "adjust": -15 } }  // nudge −15 s
{ "type": "stint_reset" }
```

Notes:
- Correction is **absolute** by default (the offset itself, not a delta) — send
  the whole offset each time you set it; use `{adjust:N}` only for a relative bump.
- Positive correction = stint shows *more* elapsed (started earlier than
  `stint_start`); negative = less.
- State is persisted on the car, so after a restart the stint resumes at the
  correct elapsed time without re-sending.

> **Note — race countdown is device-side, not server-driven.** The big race clock
> now counts **down** from the race duration (default 6 h), anchored to a wall-clock
> start time stored on the car (`race_config.json`: `start_epoch`, `duration_secs`,
> `correction_secs`), so it survives an app restart. The server does **not** need to
> send `race_time` for this display. If you later want the server to set/adjust it
> remotely (start moment + a ± correction), tell us and we'll add a `race_config`
> command — for now it's configured on the car.

---

## 3. Acknowledgements

Any command that includes `"id"` triggers a reply on `…/comm`:

```json
{ "type": "ack", "ackId": "<the id you sent>", "ok": true }
{ "type": "ack", "ackId": "<the id you sent>", "ok": false, "reason": "invalid" }
```

`reason` is one of `unknown` (no such control), `invalid` (bad value), `not_allowed`
(refused by the car's policy), `busy` (the dash can't take it right now, e.g. a menu is open),
`unavailable` (the dash has no such feature in this build, e.g. `view` while the console UI is off),
`rate_limited`, `error` (the car failed to apply it). The delayed ack of a `button` press
(sent once the screen has handled it) also carries `"ok": true`.

Ack = **received and accepted or rejected** (fired even for unknown/invalid bodies). It is **not** a
guarantee of effect. The reliable confirmation of effect is the **display
mirror** in telemetry (§4.1, `display_flag` / `display_message` /
`display_position`).

---

## 4. Car → server data

### 4.1 Telemetry (`…/telemetry`, ~4 Hz)

Only sent when a **`sessionId`** is set on the car (the broker drops samples
without it). Shape:

```json
{
  "sessionId": "cmqf872iq0002y261ksraia95",
  "ts": 1718900000000,
  "lapNumber": 7,
  "lat": 51.01, "lng": 20.50, "speedKmh": 142.3,
  "coolantTempC": 88.0, "oilTempC": 104.0, "oilPressureBar": 4.2, "fuelPct": 61.0,
  "extra": {
    "rpm": 6420, "throttle": 82, "intake_temp": 41,
    "obd": { "connected": true, "state": "connected", "via": "elm-monitor" },
    "obd_connected": true,
    "display_flag": "yellow",          // mirror: what the dash shows now ("" if none)
    "display_message": "BOX IN 3 LAPS",
    "display_position": 4,             // 0 = none shown
    "display_stint": 2176.0,           // on-car stint elapsed, seconds (~1 Hz)
    "display_mode": "...",
    "available_profiles": ["Default","KUBA","Milosz", "..."],
    "display_panels": [...], "display_panel_names": [...], "display_panel_sensors": [...]
  }
}
```

**Top-level schema fields** (mapped from car sensors):
- `lat` ← gps_latitude (°)
- `lng` ← gps_longitude (°)
- `speedKmh` ← gps_speed (km/h)
- `coolantTempC` ← coolant_temp (°C)
- `oilTempC` ← oil_temp (°C)
- `oilPressureBar` ← oil_pressure (bar)
- `fuelPct` ← fuel_level (%)

Everything else the car produces (OBD channels, tyre temps/pressures, etc.)
appears under **`extra`** keyed by its raw sensor key. The full catalogue of
channels and their meaning is published once per connect — see Definitions.

### 4.0 Channel names (changed 2026-10-06)

A channel is named after **what it measures**, not where it came from, so the same
quantity has one key on every car. The car's profile (`cars/<car>.json`) decides which
source provides it. Old → new:

| until 2026-10-06 | now |
|---|---|
| `obd_coolant_temp`, `water_temperature` | `coolant_temp` (top-level `coolantTempC` on every car now) |
| `obd_oil_temp`, `oil_temperature` | `oil_temp` (top-level `oilTempC`) |
| `obd_ambient_temp`, `ambient_temperature` | `ambient_temp` |
| `obd_intake_temp` | `intake_temp` |
| `obd_rpm` | `rpm` |
| `obd_vehicle_speed` | `speed` |
| `obd_accel_pos` | `accel_pedal` |
| `obd_throttle_pos` | `throttle` |
| `obd_engine_load` | `engine_load` |
| `obd_maf` | `air_flow` |
| `obd_timing_adv` | `ignition_timing` |
| `obd_short_fuel_trim`, `obd_long_fuel_trim` | `fuel_trim_short`, `fuel_trim_long` |
| `obd_lambda_o2`, `obd_lambda_cmd`, `obd_o2_current` | `lambda`, `lambda_target`, `o2_current` |
| `obd_baro` | `baro_pressure` |
| `obd_module_voltage` | `battery_voltage` |
| `cabin_temp`, `bay_temp`, `trunk_temp`, `gearbox_temp`, `diff_temp` | `cabin_temperature`, `bay_temperature`, `trunk_temperature`, `gearbox_temperature`, `diff_temperature` (what the Pico boards always sent) |

`obd_map` and `obd_fuel_status` are gone (no car provides them). The definitions
message (§4.3) lists **only the channels this car's running sources publish**, with this
car's limits. New: `fuel_litres` (L in the tank, Corolla).

### 4.1.1 OBD / engine-CAN channels (inside `extra`)

All OBD data arrives under `extra.<key>`. There are **two rate classes** — read
them differently:

**A. Broadcast channels — fast (~monitor rate, arrive every telemetry frame).**
Sniffed passively off the car's CAN via the ELM327 in monitor mode.
- `rpm` — engine RPM (rpm)
- `throttle` — throttle position (%)
- `accel_pedal` — accelerator pedal (%)
- `coolant_temp` — coolant temp (°C)
- `intake_temp` — intake air temp (°C)
- `speed` — speed (km/h) — prefer top-level `speedKmh` (GPS) as authoritative
- `brake_pressure` — brake pressure (kPa)
- `brake_switch` — brake pedal (0/1)
- `clutch_switch` — clutch pedal (0/1)
- `steering_angle` — steering angle, + = right (°)
- `wheel_speed_fl` / `fr` / `rl` / `rr` — per-wheel speed (km/h)

**B. Diagnostic channels — slow (request-only, refreshed ~every 12 s).**
These are polled in monitor mode's spare slot, so a value can be **up to ~12 s
old** and briefly absent between polls. Good for trends/health, NOT for
high-rate telemetry. Treat a missing key as "not yet reported", not zero.
- `engine_load` — calculated engine load (%)
- `obd_map` — manifold abs. pressure / MAP (kPa)
- `baro_pressure` — barometric pressure (kPa)
- `ignition_timing` — ignition timing advance (°)
- `fuel_trim_short` — short-term fuel trim (%)
- `fuel_trim_long` — long-term fuel trim (%)
- `obd_fuel_status` — fuel-system status (enum code)
- `lambda_target` — commanded lambda, ≈1.0 closed loop (λ)
- `lambda` — measured lambda (λ)
- `o2_current` — O2 sensor current (mA)
- `battery_voltage` — ECU/battery voltage, ~13.5 V = charging (V)
- `air_flow` — MAF air-flow rate (g/s)

> **NEW (2026-09):** `battery_voltage` and `air_flow` were just added, and the
> whole diagnostic group (load / MAP / baro / timing / trims / lambda / O2) now
> actually reports live (a fix re-enabled the request-only poll). All appear in
> `extra` and in the Definitions catalogue automatically — no schema change
> needed server-side, but add gauges/labels for them if you display OBD data.
>
> **Not available over OBD on this car:** engine **oil temperature** and **oil
> pressure** are NOT exposed by the ECU — they come from the car's own analog
> sensors and are the top-level `oilTempC` / `oilPressureBar` fields instead.

### 4.2 Status heartbeat (`…/comm`, every 10 s)

Proves liveness even with no session. Also sent `online` on connect, `offline`
on graceful stop, and an `offline` LWT is fired by the broker on ungraceful drop.

```json
{
  "type": "status", "state": "online", "carKey": "car-95",
  "ts": 1718900000000, "sessionId": "…|null", "lapNumber": 7,
  "buffered": 0,            // telemetry frames queued on disk (offline backlog)
  "droppedCongested": 0,    // live frames shed under back-pressure
  "obd": { "connected": true, "state": "connected", "via": "elm-monitor" }
}
```

**Recommendation:** debounce brief `offline`/`online` blips — on a phone-hotspot
uplink the car can momentarily drop; treat a short gap as still-alive.

### 4.3 Definitions (`…/comm`, once per connect)

Tells the server every channel's meaning so it needn't be tagged per frame:

```json
{
  "type": "definitions", "carKey": "car-95", "ts": 1718900000000,
  "sources": { "obd": "OBD / Engine CAN", "front": "...", "...": "..." },
  "sensors": [
    { "key": "rpm", "label": "Engine RPM", "unit": "rpm",
      "source": "obd", "category": "engine", "status": "live" },
    { "key": "coolant_temp", "label": "Water Temperature", "unit": "°C",
      "source": "analog", "category": "temperature", "status": "live",
      "min": 50, "warning": 95, "alarm": 100, "max": 110, "alarmDirection": "high" }
  ]
}
```
The 12 gauge sensors also carry `min/warning/alarm/max/alarmDirection` so the
server can render gauges 1:1. Re-sent live when a threshold is edited on the car.

### 4.4 Driver messages (`…/comm`)

When the driver sends a predefined message it arrives as:

```json
{ "type": "text", "body": "<message>", "driver": "<name>" }
```

### 4.5 Applied controls (`…/comm`)

Every setting or action the car applies — from the pit wall or from the car itself
(driver keyboard, menu) — is reported, so the pit wall knows the car's current choices.
Not reported: `button` presses (the display mirror covers them) and the pit wall's own
periodic information (`race_time`, `position`, `target_lap`, `best_lap`, `gap_ahead`).
`layout` is reported once the screen has switched, with the layout actually shown:

```json
{ "type": "control", "name": "layout", "kind": "setting", "source": "local",
  "value": { "index": 1, "name": "Silnik" } }
```

`source` is `local` (changed in the car) or `remote` (pit wall). `kind` is `setting`
(has a current value) or `action` (one-off).

The definitions message (§4.3) also carries `"controls": [...]`, one entry per control:
`{ "name", "kind", "label", "aliases", "schema", "allowed": { "local", "remote" } }`.

---

### 4.6 Driver screen: main menu and modes (`display_state.ui.shell`, since 2026-10-07)

The `display_state` the car pushes on `…/comm` (and embeds in telemetry) carries, in `ui.shell`,
exactly what the app shell shows — reported by the car, never guessed:

```json
"shell": {
  "base":    { "kind": "home" | "mode" | "list" | "menu" | "text" | "value_edit" | "track_detail"
                       | "track_record" | "gate_editor" | "layout_editor",
               "title": "Tory", "hint": "↑↓ wybierz · OK otwórz · ESC wróć", "…": "page fields" },
  "overlay": { "kind": "confirm" | "message", "title": "…", "message": "…" } | null,
  "toast":   { "text": "Zapisano tor: Słomczyn", "level": "info" | "ok" | "error" } | null,
  "depth": 2,
  "crumbs": ["Menu", "Tory"]
}
```

Page fields per `kind`: `docs/superpowers/specs/2026-10-07-menu-glowne-design.md` §5.5. In a drive
or race `base.kind` is `"mode"` with `mode` = `"drive"` / `"race"`, `startedAt` (unix s) and, for a
race, `track: {name, sectors}`.

Lap events (car-internal bus, the source of `lapNumber`): `event/lap_completed` now carries
`sectors` (one per sector, up to 5, `null` = gate missed) next to the old `s1`/`s2`/`s3`, and
`certain` (false when a start/finish crossing is in doubt, e.g. a GPS gap over the line — such a lap
is never the best, and `best_lap_time` is `null` until a certain lap exists). Laps are numbered from
the first crossing of the start/finish line after the race mode starts.

## 5. Quick reference — command cheat sheet

```json
{ "type": "flag",      "body": "yellow" }
{ "type": "box_now",   "body": "BOX THIS LAP" }
{ "type": "message",   "body": "BOX IN 3 LAPS" }
{ "type": "position",  "body": 4 }
{ "type": "race_time", "body": { "elapsedMs": 125000, "running": true } }
{ "type": "profile",   "body": { "profile": "KUBA", "config": 0 } }
{ "type": "button",     "body": "OK" }
{ "type": "target_lap", "body": "1:45.3" }
{ "type": "best_lap",   "body": "1:57.723" }
{ "type": "gap",        "body": 33.287 }
{ "type": "stint_start" }
{ "type": "stint_correction", "body": "36:00" }
{ "type": "stint_set", "body": "36:00" }
{ "type": "stint_reset" }
```
Add `"id": "<uuid>"` to any of them to get an `ack` back on `…/comm`.
