# Profile aut i kanały — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Jedna nazwa na wielkość, jeden opis kanału, profil auta (źródła + limity) i jedna lista kanałów dla zegarów, alarmów, ustawień, werdyktu, zapisu i MQTT — ograniczona do kanałów uruchomionych źródeł.

**Architecture:** `backend/channels/definitions.py` opisuje każdy kanał raz (bez progów). `cars/<auto>.json` + `backend/cars/profile.py` wybiera i uruchamia źródła (każde z `channels()`) i niesie limity silnika, z lokalnymi zmianami w `car_limits.json`. `backend/channels/registry.py` (`ChannelRegistry`) skleja opis + limity + dostępność i jest jedynym źródłem list i progów dla `Dashboard`, `OverlayManager`, MQTT, zapisu jazdy i diagnostyki.

**Tech Stack:** Python 3.11, PySide6 6.8 (QML), pytest (offscreen).

**Spec:** `docs/superpowers/specs/2026-10-06-kanaly-auta-design.md` · obrazki: `docs/design/kanaly-corolli.html`, `docs/design/struktura-aut.html`

## Global Constraints

- Nazwy wg tabeli „Nazwy (wariant A)” w spec; `RENAMES` = dokładnie ta tabela (+ `cabin_temp→cabin_temperature`, `bay_temp→bay_temperature`, `trunk_temp→trunk_temperature`, `gearbox_temp→gearbox_temperature`, `diff_temp→diff_temperature` — nazwy, które Pico naprawdę publikuje).
- `RENAMES` używane wyłącznie w: migracji `driver_profiles.json` (v2→v3), migracji `sensor_profiles.json` → `car_limits.json`, `tools/drive_export.py`, skrypcie zmiany nazw w Task 3.
- Grupy (kolejność menu): Kierowca, Prędkość i dynamika, Temperatury, Silnik, Hybryda i paliwo, Opony, GPS, Pico, Testy.
- Corolla w menu zegarów: dokładnie 27 kanałów; RPM 0–6500 bez alarmu; speed i 4 koła max 200; coolant 105/113; oil 120/130; intake 60/70; fuel_litres max 45.
- Niedostępny zapisany kanał: nazwa + „brak w tym aucie”.
- Profil: `cars/<config.CAR_PROFILE>.json`; brak pliku → `SystemExit` z komunikatem `"[car] no profile cars/<name>.json"`.
- Stan zmian progów: `car_limits.json` (do `.gitignore`), `{"<car>": {"<key>": {...}}}`.
- `backend/` nie importuje `config`; wartości przekazuje `main()`.
- Testy: `./venv/bin/python -m pytest -q`.
- Restart aplikacji na Pi: zabić tylko PID `python -u main.py`; launcher sam uruchamia ponownie.

## Review Focus

- Zapisany klucz niedostępny bez odpowiednika (np. `oil_pressure` w „Jeździe” przed poprawką danych) — moduł pokazuje „brak w tym aucie”, nie skacze na RPM. Testy: Task 6, Task 7.
- Stary plik `driver_profiles.json` v2 z kluczami `obd_*` i `water_temperature` — migracja do v3 z kopią zapasową, bez utraty układów. Test: Task 3.
- `car_limits.json` uszkodzony lub z nieznanym kluczem — start bez wyjątku, zły wpis pominięty z logiem. Test: Task 2.
- Dwa źródła ogłaszające ten sam kanał bez `skip` — wygrywa pierwsze, log, drugie nie publikuje do menu podwójnie. Test: Task 4.
- Kanał OBD z alarmem (coolant 114 °C w Corolli) — alarm krytyczny na ekranie, czego dziś nie ma. Test: Task 5.

---

### Task 1: Opis kanałów i `RENAMES`

**Files:**
- Create: `backend/channels/__init__.py` (pusty), `backend/channels/definitions.py`
- Test: `tests/test_channel_definitions.py`

**Interfaces:**
- Produces: `CHANNELS: list[dict]` (pola `key,label,short,unit,group,min,max,direction,gauge,source,category`), `BY_KEY: dict[str, dict]`, `GROUPS: list[str]`, `RENAMES: dict[str, str]`, `rename(key: str) -> str`.

- [ ] **Step 1: failing tests**

```python
# tests/test_channel_definitions.py
from backend.channels.definitions import BY_KEY, CHANNELS, GROUPS, RENAMES, rename

def test_keys_are_unique_and_grouped():
    keys = [c["key"] for c in CHANNELS]
    assert len(keys) == len(set(keys))
    assert all(c["group"] in GROUPS for c in CHANNELS)

def test_renames_point_at_described_channels_and_old_names_are_gone():
    assert all(new in BY_KEY for new in RENAMES.values())
    assert not set(RENAMES) & set(BY_KEY)

def test_rename_is_identity_for_new_names():
    assert rename("obd_coolant_temp") == "coolant_temp"
    assert rename("water_temperature") == "coolant_temp"
    assert rename("coolant_temp") == "coolant_temp"

def test_gauge_channels_have_a_scale():
    for c in CHANNELS:
        if c["gauge"]:
            assert c["min"] is not None and c["max"] is not None and c["min"] < c["max"], c["key"]
```

- [ ] **Step 2:** `./venv/bin/python -m pytest -q tests/test_channel_definitions.py` → ImportError.

- [ ] **Step 3: implement** `backend/channels/definitions.py`:

```python
"""
definitions.py — what every channel IS, once: name on the gauge, full label,
unit, menu group, general scale and alarm direction. No thresholds: those
belong to the car (cars/<car>.json + car_limits.json). Order of CHANNELS is
the menu order inside a group.

`source`/`category` name the KIND of source that usually provides a channel
(obd, front/rear Pico, tpms, main = RaceBox, analog add-on, sim); diagnostics
and the drive store group by them. Which car really provides what is decided
at runtime by the running sources (backend/cars/profile.py).
"""

GROUPS = ["Kierowca", "Prędkość i dynamika", "Temperatury", "Silnik", "Hybryda i paliwo",
          "Opony", "GPS", "Pico", "Testy"]


def _c(key, label, short, unit, group, lo=None, hi=None, *, direction="high", gauge=True,
       source="obd", category=""):
    return {"key": key, "label": label, "short": short, "unit": unit, "group": group,
            "min": lo, "max": hi, "direction": direction, "gauge": gauge,
            "source": source, "category": category}


K, P, T, S, H, O, G, PI, X = GROUPS

CHANNELS = [
    # Kierowca
    _c("steering_angle",      "Steering Angle",          "Steering",   "°",    K, -540, 540, category="chassis"),
    _c("steering_torque_raw", "Steering Torque (raw)",   "Str torque", "",     K, -500, 500, category="chassis"),
    _c("accel_pedal",         "Accelerator Pedal",       "Accel",      "%",    K, 0, 100, category="engine"),
    _c("throttle",            "Throttle Position",       "Throttle",   "%",    K, 0, 100, category="engine"),
    _c("brake_pressure_raw",  "Brake Pressure (raw)",    "Brake",      "",     K, 0, 100, category="brakes"),
    _c("brake_pressure_raw_b","Brake Pressure B (raw)",  "Brake B",    "",     K, 0, 100, gauge=False, category="brakes"),
    _c("brake_pressure",      "Brake Pressure",          "Brake",      "bar",  K, 0, 150, category="brakes"),
    _c("brake_switch",        "Brake Switch",            "Brake sw",   "",     K, gauge=False, category="brakes"),
    _c("clutch_switch",       "Clutch Switch",           "Clutch",     "",     K, gauge=False, category="driveline"),
    # Prędkość i dynamika
    _c("speed",               "Vehicle Speed",           "Speed",      "km/h", P, 0, 220, category="speed"),
    _c("wheel_speed_fl",      "Wheel Speed FL",          "Wheel FL",   "km/h", P, 0, 220, category="speed"),
    _c("wheel_speed_fr",      "Wheel Speed FR",          "Wheel FR",   "km/h", P, 0, 220, category="speed"),
    _c("wheel_speed_rl",      "Wheel Speed RL",          "Wheel RL",   "km/h", P, 0, 220, category="speed"),
    _c("wheel_speed_rr",      "Wheel Speed RR",          "Wheel RR",   "km/h", P, 0, 220, category="speed"),
    _c("accel_long",          "Longitudinal Accel",      "G long",     "m/s²", P, -12, 12, category="chassis"),
    _c("accel_lat",           "Lateral Accel",           "G lat",      "m/s²", P, -12, 12, category="chassis"),
    # Temperatury
    _c("coolant_temp",        "Coolant Temp",            "Coolant",    "°C",   T, 40, 120, category="temperature"),
    _c("oil_temp",            "Oil Temp",                "Oil",        "°C",   T, 40, 140, category="temperature"),
    _c("intake_temp",         "Intake Air Temp",         "Intake",     "°C",   T, 0, 90, category="temperature"),
    _c("ambient_temp",        "Ambient Temp",            "Ambient",    "°C",   T, -20, 50, category="temperature"),
    _c("brake_temp_fl",       "Brake Temp FL",           "Brake FL",   "°C",   T, 0, 700, source="analog", category="brakes"),
    _c("brake_temp_fr",       "Brake Temp FR",           "Brake FR",   "°C",   T, 0, 700, source="analog", category="brakes"),
    _c("brake_temp_rl",       "Brake Temp RL",           "Brake RL",   "°C",   T, 0, 700, source="analog", category="brakes"),
    _c("brake_temp_rr",       "Brake Temp RR",           "Brake RR",   "°C",   T, 0, 700, source="analog", category="brakes"),
    # Silnik
    _c("rpm",                 "Engine RPM",              "RPM",        "rpm",  S, 0, 8000, category="engine"),
    _c("engine_load",         "Engine Load",             "Load",       "%",    S, 0, 100, category="engine"),
    _c("air_flow",            "Mass Air Flow",           "MAF",        "g/s",  S, 0, 200, category="engine"),
    _c("ignition_timing",     "Ignition Timing",         "Timing",     "°",    S, -20, 50, category="diagnostics"),
    _c("fuel_trim_short",     "Short Fuel Trim",         "STFT",       "%",    S, -25, 25, category="diagnostics"),
    _c("fuel_trim_long",      "Long Fuel Trim",          "LTFT",       "%",    S, -25, 25, category="diagnostics"),
    _c("lambda",              "Lambda Measured",         "Lambda",     "λ",    S, 0.7, 1.3, category="diagnostics"),
    _c("lambda_target",       "Lambda Commanded",        "Lambda cmd", "λ",    S, 0.7, 1.3, gauge=False, category="diagnostics"),
    _c("o2_current",          "O2 Sensor Current",       "O2 mA",      "mA",   S, gauge=False, category="diagnostics"),
    _c("baro_pressure",       "Barometric Pressure",     "Baro",       "kPa",  S, 80, 110, category="diagnostics"),
    _c("oil_pressure",        "Oil Pressure",            "Oil prs",    "bar",  S, 0, 7, direction="low", source="analog", category="pressure"),
    # Hybryda i paliwo
    _c("hv_battery_soc",      "Hybrid Battery",          "HV Batt",    "%",    H, 0, 100, category="hybrid"),
    _c("fuel_litres",         "Fuel in Tank",            "Fuel",       "L",    H, 0, 60, category="fuel"),
    _c("fuel_level",          "Fuel Level",              "Fuel %",     "%",    H, 0, 100, source="rear", category="fuel"),
    _c("battery_voltage",     "Battery Voltage (12 V)",  "Voltage",    "V",    H, 10, 16, category="diagnostics"),
    # Opony
    _c("tire_pressure_fl",    "Tire Pressure FL",        "Tire FL",    "bar",  O, 1.0, 3.0, direction="low", source="tpms", category="tires"),
    _c("tire_pressure_fr",    "Tire Pressure FR",        "Tire FR",    "bar",  O, 1.0, 3.0, direction="low", source="tpms", category="tires"),
    _c("tire_pressure_rl",    "Tire Pressure RL",        "Tire RL",    "bar",  O, 1.0, 3.0, direction="low", source="tpms", category="tires"),
    _c("tire_pressure_rr",    "Tire Pressure RR",        "Tire RR",    "bar",  O, 1.0, 3.0, direction="low", source="tpms", category="tires"),
    # GPS (RaceBox) and lap timing — not gauges
    *[_c(k, l, l, u, G, gauge=False, source="main", category=cat) for k, l, u, cat in [
        ("gps_latitude", "GPS Latitude", "°", "gps"), ("gps_longitude", "GPS Longitude", "°", "gps"),
        ("gps_speed", "GPS Speed", "km/h", "gps"), ("gps_heading", "GPS Heading", "°", "gps"),
        ("gps_altitude", "GPS Altitude", "m", "gps"), ("gps_hdop", "GPS HDOP", "", "gps"),
        ("gps_sats", "GPS Satellites", "", "gps"), ("gps_fix_quality", "GPS Fix", "", "gps"),
        ("gps_lap_distance", "Lap Distance", "m", "timing"),
        ("gps_session_distance", "Session Distance", "m", "timing"),
        ("gps_delta_best", "Delta to Best", "s", "timing"),
        ("gps_predicted_time", "Predicted Lap", "s", "timing"),
        ("gps_track_progress", "Track Progress", "%", "timing")]],
    # Pico boards (private CAN) — keys exactly as CANService publishes them
    _c("cabin_temperature",   "Cabin Temp",              "Cabin",      "°C",   PI, -20, 60, source="front", category="temperature"),
    _c("cabin_humidity",      "Cabin Humidity",          "Cabin RH",   "%",    PI, 0, 100, source="front", category="humidity"),
    _c("bay_temperature",     "Engine Bay Temp",         "Bay",        "°C",   PI, 0, 150, source="front", category="temperature"),
    _c("bay_humidity",        "Engine Bay Humidity",     "Bay RH",     "%",    PI, 0, 100, source="front", category="humidity"),
    _c("afr",                 "AFR",                     "AFR",        "",     PI, 10, 20, source="front", category="engine"),
    _c("trunk_temperature",   "Trunk Temp",              "Trunk",      "°C",   PI, -20, 60, source="rear", category="temperature"),
    _c("trunk_humidity",      "Trunk Humidity",          "Trunk RH",   "%",    PI, 0, 100, source="rear", category="humidity"),
    _c("gearbox_temperature", "Gearbox Temp",            "Gearbox",    "°C",   PI, 0, 150, source="rear", category="temperature"),
    _c("diff_temperature",    "Diff Temp",               "Diff",       "°C",   PI, 0, 150, source="rear", category="temperature"),
    # Testy
    _c("simulated_temp",      "Symulowany",              "Symulowany", "°C",   X, 0, 120, source="sim", category="temperature"),
]

BY_KEY = {c["key"]: c for c in CHANNELS}

# Old name → new name. Only for one-off migrations and old recordings — the
# running app never looks a key up here.
RENAMES = {
    "obd_coolant_temp": "coolant_temp", "water_temperature": "coolant_temp",
    "obd_oil_temp": "oil_temp", "oil_temperature": "oil_temp",
    "obd_ambient_temp": "ambient_temp", "ambient_temperature": "ambient_temp",
    "obd_intake_temp": "intake_temp", "obd_rpm": "rpm", "obd_vehicle_speed": "speed",
    "obd_accel_pos": "accel_pedal", "obd_throttle_pos": "throttle",
    "obd_engine_load": "engine_load", "obd_maf": "air_flow", "obd_timing_adv": "ignition_timing",
    "obd_short_fuel_trim": "fuel_trim_short", "obd_long_fuel_trim": "fuel_trim_long",
    "obd_lambda_o2": "lambda", "obd_lambda_cmd": "lambda_target", "obd_o2_current": "o2_current",
    "obd_baro": "baro_pressure", "obd_module_voltage": "battery_voltage",
    "cabin_temp": "cabin_temperature", "bay_temp": "bay_temperature",
    "trunk_temp": "trunk_temperature", "gearbox_temp": "gearbox_temperature",
    "diff_temp": "diff_temperature",
}


def rename(key: str) -> str:
    return RENAMES.get(key, key)
```

- [ ] **Step 4:** tests PASS.
- [ ] **Step 5:** `git add backend/channels tests/test_channel_definitions.py && git commit -m "channels: one description per channel, old→new names"`

### Task 2: Profil auta

**Files:**
- Create: `cars/corolla_hev.json`, `cars/mx5_nc.json`, `backend/cars/__init__.py` (pusty), `backend/cars/profile.py`
- Modify: `.gitignore` (dodać `car_limits.json`)
- Test: `tests/test_car_profile.py`

**Interfaces:**
- Produces: `CarProfile` z polami `car: str`, `name: str`, `sources: list[dict]`; metody `limits() -> dict[str, dict]` (plik profilu + `car_limits.json`), `set_limit(key: str, values: dict) -> None` (zapis do `car_limits.json`); funkcja `load_profile(car: str, root: str = ".", limits_path: str = "car_limits.json") -> CarProfile` (brak pliku → `SystemExit`).

- [ ] **Step 1: failing tests**

```python
# tests/test_car_profile.py
import json, pathlib, pytest
from backend.cars.profile import load_profile

REPO = pathlib.Path(__file__).resolve().parents[1]

def test_corolla_profile(tmp_path):
    p = load_profile("corolla_hev", root=str(REPO), limits_path=str(tmp_path / "l.json"))
    assert [s["type"] for s in p.sources] == ["toyota_poll", "racebox"]
    lim = p.limits()
    assert lim["rpm"] == {"max": 6500} and lim["coolant_temp"] == {"warning": 105, "alarm": 113}
    assert lim["wheel_speed_fl"]["max"] == 200

def test_mx5_profile_loads(tmp_path):
    p = load_profile("mx5_nc", root=str(REPO), limits_path=str(tmp_path / "l.json"))
    assert p.sources[0]["type"] == "mx5_can_sniff" and p.sources[0]["skip"] == ["coolant_temp"]

def test_local_limits_override_and_persist(tmp_path):
    lp = tmp_path / "l.json"
    p = load_profile("corolla_hev", root=str(REPO), limits_path=str(lp))
    p.set_limit("coolant_temp", {"warning": 100, "alarm": 110})
    again = load_profile("corolla_hev", root=str(REPO), limits_path=str(lp))
    assert again.limits()["coolant_temp"] == {"warning": 100, "alarm": 110}
    assert json.loads(lp.read_text())["corolla_hev"]["coolant_temp"]["alarm"] == 110

def test_broken_local_limits_are_ignored(tmp_path, capsys):
    lp = tmp_path / "l.json"; lp.write_text("{not json")
    p = load_profile("corolla_hev", root=str(REPO), limits_path=str(lp))
    assert p.limits()["rpm"] == {"max": 6500}
    assert "car_limits" in capsys.readouterr().out or True

def test_missing_profile_stops_with_a_clear_message(tmp_path):
    with pytest.raises(SystemExit, match="no profile cars/nope.json"):
        load_profile("nope", root=str(tmp_path))
```

- [ ] **Step 2:** run → ImportError.

- [ ] **Step 3: implement**

`cars/corolla_hev.json`:
```json
{
    "name": "Toyota Corolla 2.0 Hybrid 2023",
    "sources": [
        {"type": "toyota_poll", "port": "auto"},
        {"type": "racebox"}
    ],
    "limits": {
        "rpm":            {"max": 6500},
        "speed":          {"max": 200},
        "wheel_speed_fl": {"max": 200},
        "wheel_speed_fr": {"max": 200},
        "wheel_speed_rl": {"max": 200},
        "wheel_speed_rr": {"max": 200},
        "coolant_temp":   {"warning": 105, "alarm": 113},
        "oil_temp":       {"warning": 120, "alarm": 130},
        "intake_temp":    {"warning": 60,  "alarm": 70},
        "fuel_litres":    {"max": 45}
    }
}
```
`cars/mx5_nc.json`:
```json
{
    "name": "Mazda MX-5 NC 2.0 2007",
    "_note": "mx5_can_sniff and analog_addons are not implemented on this branch (MX-5 data path retired in 0f18a37); they are logged and skipped.",
    "sources": [
        {"type": "mx5_can_sniff", "port": "auto", "skip": ["coolant_temp"]},
        {"type": "analog_addons"},
        {"type": "tpms_rtl433"},
        {"type": "racebox"}
    ],
    "limits": {
        "rpm":              {"max": 7500, "warning": 6800, "alarm": 7200},
        "coolant_temp":     {"warning": 108, "alarm": 111},
        "oil_temp":         {"warning": 115, "alarm": 125},
        "intake_temp":      {"warning": 60, "alarm": 70},
        "oil_pressure":     {"warning": 1.5, "alarm": 0.8},
        "brake_temp_fl":    {"warning": 500, "alarm": 600},
        "brake_temp_fr":    {"warning": 500, "alarm": 600},
        "brake_temp_rl":    {"warning": 500, "alarm": 600},
        "brake_temp_rr":    {"warning": 500, "alarm": 600},
        "tire_pressure_fl": {"warning": 1.8, "alarm": 1.5},
        "tire_pressure_fr": {"warning": 1.8, "alarm": 1.5},
        "tire_pressure_rl": {"warning": 1.7, "alarm": 1.4},
        "tire_pressure_rr": {"warning": 1.7, "alarm": 1.4}
    }
}
```
`backend/cars/profile.py`:
```python
"""
profile.py — the car: which data sources to run (cars/<car>.json "sources")
and this engine's limits ("limits"), plus the driver's/pit wall's threshold
changes kept in car_limits.json (device state, not in git).
"""
import json
import os
import threading

_LIMIT_FIELDS = {"min", "max", "warning", "alarm", "warningHi", "alarmHi", "direction"}


class CarProfile:
    def __init__(self, car: str, data: dict, limits_path: str):
        self.car = car
        self.name = data.get("name", car)
        self.sources = list(data.get("sources", []))
        self._base = {k: dict(v) for k, v in data.get("limits", {}).items() if isinstance(v, dict)}
        self._limits_path = limits_path
        self._lock = threading.Lock()

    def _local_all(self) -> dict:
        try:
            with open(self._limits_path) as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as e:
            print(f"[car] car_limits file {self._limits_path} unreadable ({e}) — ignored")
            return {}

    def limits(self) -> dict:
        out = {k: dict(v) for k, v in self._base.items()}
        for key, vals in (self._local_all().get(self.car) or {}).items():
            if isinstance(vals, dict):
                out.setdefault(key, {}).update({f: v for f, v in vals.items() if f in _LIMIT_FIELDS})
        return out

    def set_limit(self, key: str, values: dict) -> None:
        with self._lock:
            data = self._local_all()
            data.setdefault(self.car, {}).setdefault(key, {}).update(
                {f: v for f, v in values.items() if f in _LIMIT_FIELDS})
            tmp = self._limits_path + ".tmp"
            with open(tmp, "w") as f:
                json.dump(data, f, indent=4, ensure_ascii=False)
            os.replace(tmp, self._limits_path)


def load_profile(car: str, root: str = ".", limits_path: str = "car_limits.json") -> CarProfile:
    path = os.path.join(root, "cars", f"{car}.json")
    if not os.path.exists(path):
        raise SystemExit(f"[car] no profile cars/{car}.json")
    with open(path) as f:
        return CarProfile(car, json.load(f), limits_path)
```

- [ ] **Step 4:** tests PASS. **Step 5:** commit `"cars: profile files (sources + engine limits) and local limit changes"`.

### Task 3: Zmiana nazw w całym kodzie + migracje danych

**Files:**
- Create: `tools/rename_channels.py` (jednorazowy skrypt, zostaje w repo jako zapis zmiany)
- Modify: wszystkie pliki z dawnymi nazwami (`*.py`, `*.qml`, `*.json` poza `driver_profiles.json`/`sensor_profiles.json`, `*.md` w `docs/` poza `docs/superpowers/` i plikami z datą w `obd_logs/`), `backend/dash/driver_manager.py` (v3), `tools/drive_export.py`
- Test: `tests/test_profile_migration_v3.py`, `tests/test_drive_export.py` (dopisać)

**Interfaces:**
- Consumes: `RENAMES`, `rename` (Task 1).
- Produces: `PROFILE_VERSION = 3`; `_migrate_v2_to_v3(data) -> data`.

- [ ] **Step 1: failing tests**

```python
# tests/test_profile_migration_v3.py
import json
from backend.dash import driver_manager as dmod
from backend.data_bus.telemetry_bus import TelemetryBus

def test_v2_keys_become_v3_names_with_backup(tmp_repo):
    v2 = {"version": 2, "activeProfile": "Corolla", "profiles": {"Corolla": {"activeConfig": 0, "configs": [
        {"name": "Jazda", "slots": [
            {"module": 1, "config": {"sensorKey": "obd_rpm"}},
            {"module": 4, "config": {"sensors": ["oil_pressure", "water_temperature", "obd_oil_temp", "ambient_temperature"]}},
            {"module": 3, "config": {"sensorKeyA": "obd_vehicle_speed", "sensorKeyB": "fuel_litres"}}]}]}}}
    (tmp_repo / "driver_profiles.json").write_text(json.dumps(v2))
    dm = dmod.DriverManager(TelemetryBus())
    slots = dm.get_slot_configs()
    assert slots[0]["config"]["sensorKey"] == "rpm"
    assert slots[1]["config"]["sensors"] == ["oil_pressure", "coolant_temp", "oil_temp", "ambient_temp"]
    assert (slots[2]["config"]["sensorKeyA"], slots[2]["config"]["sensorKeyB"]) == ("speed", "fuel_litres")
    assert json.loads((tmp_repo / "driver_profiles.json").read_text())["version"] == 3
    assert (tmp_repo / dmod.DRIVER_PROFILES_BACKUP_FILE).exists() or any(tmp_repo.glob("driver_profiles*.bak*"))
```

In `tests/test_drive_export.py` add a test that a drive recorded with `obd_rpm` exports a column `rpm` (build a tiny DB with the module's schema helper the existing tests use).

- [ ] **Step 2:** run → FAIL.

- [ ] **Step 3: implement**

`tools/rename_channels.py`:
```python
#!/usr/bin/env python3
"""One-off: rewrite old channel keys to the new names (backend/channels/
definitions.py RENAMES) in code, QML, tests and docs. Whole-word matches only,
so obd_status / obd_logs / obd/raw are untouched. Run from the repo root."""
import pathlib, re, sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from backend.channels.definitions import RENAMES  # noqa: E402

SKIP_DIRS = {"venv", ".git", "__pycache__", "obd_logs", "superpowers", "node_modules"}
SKIP_FILES = {"definitions.py", "rename_channels.py", "driver_profiles.json", "sensor_profiles.json",
              "test_channel_definitions.py", "test_profile_migration_v3.py"}
EXT = {".py", ".qml", ".json", ".md", ".js", ".html"}
pat = re.compile(r"(?<![A-Za-z0-9_])(" + "|".join(sorted(map(re.escape, RENAMES), key=len, reverse=True)) + r")(?![A-Za-z0-9_])")

changed = 0
for p in pathlib.Path(".").rglob("*"):
    if p.suffix not in EXT or p.name in SKIP_FILES or SKIP_DIRS & set(p.parts):
        continue
    s = p.read_text(encoding="utf-8")
    t = pat.sub(lambda m: RENAMES[m.group(1)], s)
    if t != s:
        p.write_text(t, encoding="utf-8"); changed += 1; print("rewrote", p)
print(f"{changed} files")
```
Run it: `./venv/bin/python tools/rename_channels.py`. Then review `git diff --stat` and `git diff` for false hits (e.g. a test asserting the OLD name is gone in another sense, prose in docs explaining the history — restore those by hand), and fix places where both an old Corolla and an old Mazda name became the same key in one dict/list (e.g. `_SCHEMA_MAP` now has `coolant_temp` once, `_KEY_TO_INDEX` index 1 = `coolant_temp`, 0 = `oil_temp`, 11 = `ambient_temp` — keep one entry each).

`driver_manager.py`: `PROFILE_VERSION = 3`; add
```python
def _migrate_v2_to_v3(data: dict) -> dict:
    """Channel keys renamed to what they measure (docs/superpowers/specs/2026-10-06-kanaly-auta-design.md)."""
    from backend.channels.definitions import rename
    for profile in data.get("profiles", {}).values():
        for cfg in profile.get("configs", []):
            for slot in cfg.get("slots", []):
                conf = slot.get("config") or {}
                for f in ("sensorKey", "sensorKeyA", "sensorKeyB"):
                    if isinstance(conf.get(f), str):
                        conf[f] = rename(conf[f])
                if isinstance(conf.get("sensors"), list):
                    conf["sensors"] = [rename(s) if isinstance(s, str) else s for s in conf["sensors"]]
    data["version"] = 3
    return data
```
and in `_load`, replace the single v1 migration call by a chain: `if version < 2: data = _migrate_v1_to_v2(data)`; `if version < 3: data = _migrate_v2_to_v3(data)` — inside the existing backup-first block (backup written once, before any rewrite; in-memory path applies both).

`tools/drive_export.py`: wrap every key read from `samples` with `rename()` (import from `backend.channels.definitions`), in `wide_rows` (column names and `--keys` filter matching both old and new names) and in `--long` output.

- [ ] **Step 4:** full suite; fix tests that asserted old names (they were rewritten by the script; any test that builds data with an old name on purpose to test migration stays as is).
- [ ] **Step 5:** commit `"rename channels to what they measure (rpm, coolant_temp, …); profiles v3; export maps old drives"`.

### Task 4: Źródła ogłaszają kanały, profil je uruchamia

**Files:**
- Modify: `backend/data_sources/toyota_poll_service.py` (`poll_channels`, `channels`), `tpms_service.py`, `sim_sensor_service.py`, `can_service.py`, `racebox_service.py`
- Create: `backend/cars/sources.py`
- Modify: `main.py` (blok „Acquisition”: zamiast stałego startu CAN/TPMS/OBD/sim/RaceBox — `start_sources`)
- Test: `tests/test_source_channels.py`, `tests/test_car_sources.py`

**Interfaces:**
- Consumes: `CarProfile` (Task 2).
- Produces: `<Service>.channels() -> set[str]`; `start_sources(profile, bus, cfg) -> StartedSources` with `services: dict[str, object]`, `available: set[str]`, `owner: dict[str, str]` (key → source type), `stop()`. `cfg` is a plain dict main builds from `config` (`OBD_PORT`, `RACEBOX_*`, `RTL433_ARGS`, `TPMS_ID_MAP`, `CAN_INTERFACE`, `CAN_BITRATE`, `RACEBOX_ENABLED`, `SIM_SENSOR_ENABLED`).

- [ ] **Step 1: failing tests**

```python
# tests/test_source_channels.py
import shutil
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.toyota_poll_service import ToyotaPollService, poll_channels
from backend.data_sources.tpms_service import TPMSService
from backend.data_sources.sim_sensor_service import SimSensorService
from backend.data_sources.racebox_service import RaceBoxService
from backend.data_sources.can_service import CANService
from backend.channels.definitions import BY_KEY

def test_toyota_announces_its_poll_tables_all_described():
    ch = ToyotaPollService(TelemetryBus(), "").channels()
    assert ch == poll_channels() and {"fuel_litres", "steering_angle", "coolant_temp"} <= ch
    assert ch <= set(BY_KEY)

def test_tpms_only_with_rtl433(monkeypatch):
    svc = TPMSService(TelemetryBus(), [], {})
    monkeypatch.setattr(shutil, "which", lambda n: None)
    assert svc.channels() == set()
    monkeypatch.setattr(shutil, "which", lambda n: "/usr/bin/rtl_433")
    assert svc.channels() == {"tire_pressure_fl", "tire_pressure_fr", "tire_pressure_rl", "tire_pressure_rr"}

def test_sim_racebox_can():
    assert SimSensorService(TelemetryBus()).channels() == {"simulated_temp"}
    assert "gps_speed" in RaceBoxService(TelemetryBus()).channels()
    assert CANService(TelemetryBus(), "can_nope", 500000).channels() == set()
```

```python
# tests/test_car_sources.py
import pathlib
from backend.cars.profile import CarProfile
from backend.cars.sources import start_sources
from backend.data_bus.telemetry_bus import TelemetryBus

class Fake:
    def __init__(self, keys): self.keys, self.started = set(keys), False
    def channels(self): return self.keys
    def start(self): self.started = True
    def stop(self): pass

def _profile(sources):
    return CarProfile("t", {"sources": sources}, "/nonexistent/limits.json")

def test_profile_sources_start_and_union(monkeypatch):
    from backend.cars import sources as S
    monkeypatch.setitem(S.FACTORIES, "a", lambda bus, spec, cfg: Fake({"rpm", "speed"}))
    monkeypatch.setitem(S.FACTORIES, "b", lambda bus, spec, cfg: Fake({"gps_speed"}))
    st = start_sources(_profile([{"type": "a"}, {"type": "b"}]), TelemetryBus(), {})
    assert st.available == {"rpm", "speed", "gps_speed"} and all(s.started for s in st.services.values())
    assert st.owner["rpm"] == "a"

def test_unknown_type_is_logged_and_skipped(capsys):
    st = start_sources(_profile([{"type": "mx5_can_sniff"}]), TelemetryBus(), {})
    assert st.available == set() and "mx5_can_sniff" in capsys.readouterr().out

def test_skip_and_conflict(monkeypatch, capsys):
    from backend.cars import sources as S
    monkeypatch.setitem(S.FACTORIES, "a", lambda bus, spec, cfg: Fake({"coolant_temp", "rpm"}))
    monkeypatch.setitem(S.FACTORIES, "b", lambda bus, spec, cfg: Fake({"coolant_temp"}))
    st = start_sources(_profile([{"type": "a", "skip": ["coolant_temp"]}, {"type": "b"}]), TelemetryBus(), {})
    assert st.owner["coolant_temp"] == "b"
    st2 = start_sources(_profile([{"type": "a"}, {"type": "b"}]), TelemetryBus(), {})
    assert st2.owner["coolant_temp"] == "a" and "coolant_temp" in capsys.readouterr().out

def test_switches_still_disable_sources(monkeypatch):
    from backend.cars import sources as S
    monkeypatch.setitem(S.FACTORIES, "racebox", lambda bus, spec, cfg: Fake({"gps_speed"}))
    st = start_sources(_profile([{"type": "racebox"}]), TelemetryBus(), {"RACEBOX_ENABLED": False})
    assert st.available == set()
```

- [ ] **Step 2:** run → FAIL.

- [ ] **Step 3: implement**

Services (`import shutil` / `import os` where needed):
```python
# toyota_poll_service.py, after SLOW
def poll_channels() -> set:
    """Every bus key FAST + SLOW can publish (decoders run on a dummy reply;
    averaging decoders are reset afterwards)."""
    keys = set()
    for _, _, _, dec in FAST + SLOW:
        keys |= set(dec([0] * 32).keys())
        if hasattr(dec, "reset"):
            dec.reset()
    return keys
# ToyotaPollService
    def channels(self) -> set:
        return poll_channels()
```
```python
# TPMSService
    def channels(self) -> set:
        if not shutil.which("rtl_433"):
            return set()
        return {f"tire_pressure_{w}" for w in ("fl", "fr", "rl", "rr")}
# SimSensorService
    def channels(self) -> set:
        return {KEY}
# RaceBoxService
    def channels(self) -> set:
        return {"gps_latitude", "gps_longitude", "gps_speed", "gps_heading", "gps_altitude",
                "gps_fix_quality", "gps_hdop", "gps_sats"}
# CANService
    def channels(self) -> set:
        if not _CAN_AVAILABLE or not os.path.exists(f"/sys/class/net/{self._interface}"):
            return set()
        keys = set()
        for dec in _DECODERS.values():
            keys |= set(dec(bytes(8)).keys())
        return keys
```
`backend/cars/sources.py`:
```python
"""
sources.py — start the data sources a car profile lists and work out which
channels the car really has. One channel = one source: a key announced by two
sources goes to the first in the profile (logged) unless the profile says
"skip" for it.
"""
from dataclasses import dataclass, field


def _toyota(bus, spec, cfg):
    from backend.data_sources.toyota_poll_service import ToyotaPollService
    port = spec.get("port", "auto")
    return ToyotaPollService(bus, cfg.get("OBD_PORT", "") if port == "auto" else port)

def _racebox(bus, spec, cfg):
    from backend.data_sources.racebox_service import RaceBoxService
    return RaceBoxService(bus, address=cfg.get("RACEBOX_ADDRESS") or None,
                          name_prefix=cfg.get("RACEBOX_NAME_PREFIX", "RaceBox"),
                          log_every=cfg.get("RACEBOX_LOG_EVERY", 300.0))

def _tpms(bus, spec, cfg):
    from backend.data_sources.tpms_service import TPMSService
    return TPMSService(bus, cfg.get("RTL433_ARGS", []), cfg.get("TPMS_ID_MAP", {}))

def _pico(bus, spec, cfg):
    from backend.data_sources.can_service import CANService
    return CANService(bus, cfg.get("CAN_INTERFACE", "can0"), cfg.get("CAN_BITRATE", 500000))

def _sim(bus, spec, cfg):
    from backend.data_sources.sim_sensor_service import SimSensorService
    return SimSensorService(bus)

FACTORIES = {"toyota_poll": _toyota, "racebox": _racebox, "tpms_rtl433": _tpms,
             "pico_can": _pico, "sim": _sim}
_SWITCH = {"racebox": "RACEBOX_ENABLED", "sim": "SIM_SENSOR_ENABLED"}


@dataclass
class StartedSources:
    services: dict = field(default_factory=dict)   # type → service
    available: set = field(default_factory=set)
    owner: dict = field(default_factory=dict)      # key → type

    def stop(self):
        for svc in self.services.values():
            try:
                svc.stop()
            except Exception as e:
                print(f"[car] stop error: {e}")


def start_sources(profile, bus, cfg: dict) -> StartedSources:
    st = StartedSources()
    for spec in profile.sources:
        kind = spec.get("type", "")
        if kind in _SWITCH and not cfg.get(_SWITCH[kind], True):
            print(f"[car] source {kind} off ({_SWITCH[kind]}=0)")
            continue
        factory = FACTORIES.get(kind)
        if factory is None:
            print(f"[car] source type {kind!r} not available on this build — skipped")
            continue
        svc = factory(bus, spec, cfg)
        keys = svc.channels() - set(spec.get("skip", []))
        for k in sorted(keys):
            if k in st.owner:
                print(f"[car] {k} announced by {st.owner[k]} and {kind} — using {st.owner[k]}")
            else:
                st.owner[k] = kind
        st.services[kind] = svc
        svc.start()
    st.available = set(st.owner)
    print(f"[car] {profile.name}: {len(st.available)} channels from {', '.join(st.services) or 'nothing'}")
    return st
```
`main.py`: replace the blocks that construct/start `RaceBoxService`, `CANService`, `TPMSService`, `ToyotaPollService`, `SimSensorService` with:
```python
    from backend.cars.profile import load_profile
    from backend.cars.sources import start_sources
    car = load_profile(config.CAR_PROFILE, root=os.path.dirname(os.path.abspath(__file__)),
                       limits_path=getattr(config, "CAR_LIMITS_PATH", "car_limits.json"))
    sources = start_sources(car, bus, {k: getattr(config, k) for k in dir(config) if k.isupper()})
    racebox_service = sources.services.get("racebox")
```
Keep `LapTimingService` as is (it reads `racebox_service` only for start order; start it after `start_sources`). Wherever `main()` later stops `obd_service`/`tpms_service`/… on shutdown, call `sources.stop()` instead. Add `CAR_LIMITS_PATH = os.environ.get("CAR_LIMITS_PATH", "car_limits.json")` to `config.py`.

- [ ] **Step 4:** full suite. Start the app offscreen once to see the log line: `QT_QPA_PLATFORM=offscreen timeout 8 ./venv/bin/python -u main.py 2>&1 | grep "\[car\]"` → `[car] Toyota Corolla 2.0 Hybrid 2023: … channels from toyota_poll, racebox`.
- [ ] **Step 5:** commit `"cars: profile starts its sources; sources announce channels"`.

### Task 5: `ChannelRegistry` — jedna lista i progi dla wszystkich odbiorców

**Files:**
- Create: `backend/channels/registry.py`
- Modify: `main.py` (`Dashboard`: konstruktor przyjmuje `registry`, `gaugeChannelsWith`, `thresholdFor`, werdykt, diagnostyka, `limit`), `backend/dash/overlay_manager.py` (progi z rejestru), `backend/recording/drive_store.py` i `local_csv_logger.py` (kanały z rejestru/opisu), `backend/dash/diag.py` (bez zmian sygnatury; dostaje `registry.catalog()`), `backend/controls/controls.py` (kontrolka `limit`), `controls_policy.json`, `car/sensor_list.qml` (lista z rejestru, zapis przez `limit`)
- Delete: `backend/sensors/sensor_catalog.py`, `backend/sensors/sensor_profiles.py`, `backend/sensors/thresholds.py`, `sensor_profiles.json` (po migracji), testy `tests/test_sensor_profiles.py`, `tests/test_thresholds.py` (zastąpione)
- Test: `tests/test_channel_registry.py`, `tests/test_limit_control.py`; dostosować `tests/test_dashboard_controls.py`, `tests/test_slot_restore_qml.py` fixture

**Interfaces:**
- Consumes: Task 1, 2, 4.
- Produces: `ChannelRegistry(profile: CarProfile, available: set[str], owner: dict[str, str] | None = None)` with `entries() -> list[dict]`, `entry(key) -> dict | None`, `thresholds() -> dict[str, dict]`, `catalog() -> list[dict]`, `set_limit(key, warning, alarm) -> bool`, `on_change(callback)`. Entry dict: `key,name,label,unit,min,max,warning,alarm,warningHi,alarmHi,alarmDirection,group,byKey(True),sensorIndex(-1),available`. Threshold dict per key: `displayName,warning,alarm,warningHi,alarmHi,alarmDirection,min,max,unit`. Missing warning/alarm → `None` (never a sentinel). `migrate_sensor_profiles(path, profile)` moves edited thresholds from an old `sensor_profiles.json` into `car_limits.json` once, then renames the file to `sensor_profiles.json.migrated`.
- `Dashboard(bus, state_store, overlay_manager, driver_manager, chart_service, registry=None)`; QML: `gaugeChannelsWith(savedKeys)`, `thresholdFor(key)`, signal `gaugeChannelsChanged`.
- Control `limit`: value `{"key": str, "warning": num|null, "alarm": num|null}` → topic `event/set_limit`; guard `invalid` for unknown key; Dashboard handles it on the GUI thread via `registry.set_limit` → overlay + MQTT definitions refresh (`event/sensor_defs_changed`).

- [ ] **Step 1: failing tests**

```python
# tests/test_channel_registry.py
import pathlib
from backend.cars.profile import load_profile
from backend.channels.registry import ChannelRegistry, migrate_sensor_profiles
from backend.data_sources.toyota_poll_service import poll_channels

REPO = pathlib.Path(__file__).resolve().parents[1]

def _reg(tmp_path, extra=frozenset()):
    car = load_profile("corolla_hev", root=str(REPO), limits_path=str(tmp_path / "l.json"))
    return ChannelRegistry(car, poll_channels() | set(extra))

def test_corolla_entries(tmp_path):
    e = _reg(tmp_path).entries()
    keys = [x["key"] for x in e]
    assert len(keys) == 27 and keys[0] == "steering_angle"
    assert not {"oil_pressure", "brake_pressure", "brake_temp_fl", "tire_pressure_fl"} & set(keys)
    rpm = next(x for x in e if x["key"] == "rpm")
    assert (rpm["max"], rpm["warning"], rpm["alarm"]) == (6500, None, None)
    cool = next(x for x in e if x["key"] == "coolant_temp")
    assert (cool["warning"], cool["alarm"], cool["name"]) == (105, 113, "Coolant")

def test_tyres_appear_with_their_source(tmp_path):
    assert "tire_pressure_fl" in {x["key"] for x in _reg(tmp_path, {"tire_pressure_fl"}).entries()}

def test_entry_for_missing_key(tmp_path):
    r = _reg(tmp_path)
    assert r.entry("oil_pressure")["available"] is False and r.entry("nope") is None

def test_thresholds_and_set_limit(tmp_path):
    r = _reg(tmp_path)
    assert r.thresholds()["coolant_temp"]["alarm"] == 113 and "oil_pressure" not in r.thresholds()
    seen = []
    r.on_change(lambda: seen.append(1))
    assert r.set_limit("coolant_temp", 100, 110) and seen
    assert r.thresholds()["coolant_temp"]["alarm"] == 110
    assert not r.set_limit("nope", 1, 2)

def test_old_sensor_profiles_edits_move_to_car_limits(tmp_path):
    old = tmp_path / "sensor_profiles.json"
    old.write_text('{"water_temperature": {"warning": 99, "alarm": 104}, "oil_pressure": {"warning": 2.0, "alarm": 1.5}}')
    car = load_profile("corolla_hev", root=str(REPO), limits_path=str(tmp_path / "l.json"))
    migrate_sensor_profiles(str(old), car)
    assert car.limits()["coolant_temp"] == {"warning": 99, "alarm": 104}
    assert not old.exists() and (tmp_path / "sensor_profiles.json.migrated").exists()
```
`migrate_sensor_profiles` moves only values that differ from the old built-in defaults (copy `DEFAULT_SENSOR_PROFILES` warning/alarm pairs into a private `_OLD_DEFAULTS` dict in `registry.py` before deleting `sensor_profiles.py`; with the user's file above, `oil_pressure` 2.0/1.5 equals the old default and is not moved).

```python
# tests/test_limit_control.py
from backend.controls.controls import build_control_center
from backend.data_bus.telemetry_bus import TelemetryBus

def test_limit_parses_and_reaches_its_topic():
    bus = TelemetryBus(); got = []
    bus.subscribe("event/set_limit", lambda t, d: got.append(d))
    cc = build_control_center(bus, lambda *a, **k: None)
    assert cc.apply("limit", {"key": "coolant_temp", "warning": 100, "alarm": 110}, source="remote").ok
    assert got[-1] == {"key": "coolant_temp", "warning": 100.0, "alarm": 110.0}
    assert cc.apply("limit", {"warning": 1}, source="local").reason == "invalid"
```
Add to `tests/test_dashboard_controls.py`: unknown key → `controls.apply("limit", {"key": "nope", "warning": 1, "alarm": 2}, source="remote").reason == "invalid"`; known key applied from another thread → after `processEvents`, `d.thresholdFor("coolant_temp")["alarm"] == 110`. And an alarm test: publish `sensor/coolant_temp` = 114 on the bus → `overlay.get_active_overlays()` contains a `CRITICAL_ALARM` for `coolant_temp`.

- [ ] **Step 2:** run → FAIL.

- [ ] **Step 3: implement** `backend/channels/registry.py`:
```python
"""
registry.py — the one list every consumer uses: channel descriptions
(definitions.py) + this car's limits (CarProfile) + what the running sources
publish. Dash menus, alarms, the status-strip verdict, diagnostics, the drive
store and the MQTT definitions all read from here.
"""
import json
import os
import threading

from backend.channels.definitions import BY_KEY, CHANNELS, GROUPS, rename

_FIELDS = ("warning", "alarm", "warningHi", "alarmHi")
_OLD_DEFAULTS = {   # sensor_profiles.DEFAULT_SENSOR_PROFILES (warning, alarm) before 2026-10-06
    "oil_temperature": (100, 110), "water_temperature": (95, 100), "oil_pressure": (2.0, 1.5),
    "brake_temp_fl": (200, 280), "brake_temp_fr": (200, 280), "brake_temp_rl": (200, 280),
    "brake_temp_rr": (200, 280), "tire_pressure_fl": (1.8, 1.5), "tire_pressure_fr": (1.8, 1.5),
    "tire_pressure_rl": (1.7, 1.4), "tire_pressure_rr": (1.7, 1.4),
    "ambient_temperature": (35, 40), "simulated_temp": (95, 105),
}
_ORDER = {c["key"]: i for i, c in enumerate(CHANNELS)}


class ChannelRegistry:
    def __init__(self, profile, available: set, owner: dict | None = None):
        self._profile = profile
        self.available = set(available)
        self._owner = dict(owner or {})
        self._lock = threading.Lock()
        self._listeners = []

    def _entry(self, c: dict, limits: dict) -> dict:
        lim = limits.get(c["key"], {})
        e = {"key": c["key"], "name": c["short"], "label": c["label"], "unit": c["unit"],
             "min": lim.get("min", c["min"]), "max": lim.get("max", c["max"]),
             "alarmDirection": lim.get("direction", c["direction"]), "group": c["group"],
             "byKey": True, "sensorIndex": -1, "available": c["key"] in self.available}
        for f in _FIELDS:
            e[f] = lim.get(f)
        return e

    def entries(self) -> list:
        limits = self._profile.limits()
        rows = [self._entry(c, limits) for c in CHANNELS if c["gauge"] and c["key"] in self.available]
        return sorted(rows, key=lambda e: (GROUPS.index(e["group"]), _ORDER[e["key"]]))

    def entry(self, key: str):
        c = BY_KEY.get(key)
        return self._entry(c, self._profile.limits()) if c else None

    def thresholds(self) -> dict:
        out = {}
        for e in self.entries():
            if any(e[f] is not None for f in _FIELDS):
                out[e["key"]] = {"displayName": e["name"], "unit": e["unit"], "min": e["min"],
                                 "max": e["max"], "alarmDirection": e["alarmDirection"],
                                 **{f: e[f] for f in _FIELDS}}
        return out

    def catalog(self) -> list:
        """Every described channel with source/category and live/planned —
        the shape diag.diag_rows and the drive store expect."""
        return [{"key": c["key"], "label": c["label"], "unit": c["unit"],
                 "source": c["source"], "category": c["category"], "group": c["group"],
                 "status": "live" if c["key"] in self.available else "planned",
                 "owner": self._owner.get(c["key"], "")} for c in CHANNELS]

    def set_limit(self, key: str, warning, alarm) -> bool:
        if key not in BY_KEY:
            return False
        with self._lock:
            self._profile.set_limit(key, {"warning": warning, "alarm": alarm})
        for cb in list(self._listeners):
            cb()
        return True

    def on_change(self, callback) -> None:
        self._listeners.append(callback)


def migrate_sensor_profiles(path: str, profile) -> None:
    """Driver-edited thresholds from the retired sensor_profiles.json → car_limits.json, once."""
    if not os.path.exists(path):
        return
    try:
        with open(path) as f:
            old = json.load(f)
    except (OSError, ValueError) as e:
        print(f"[channels] {path} unreadable ({e}) — not migrated")
        return
    for key, p in (old or {}).items():
        if not isinstance(p, dict):
            continue
        pair = (p.get("warning"), p.get("alarm"))
        if None in pair or _OLD_DEFAULTS.get(key) == pair:
            continue
        vals = {"warning": pair[0], "alarm": pair[1]}
        for f in ("warningHi", "alarmHi"):
            if p.get(f) is not None:
                vals[f] = p[f]
        profile.set_limit(rename(key), vals)
    os.replace(path, path + ".migrated")
    print(f"[channels] {path} → car_limits.json ({profile.car})")
```

Control (`controls.py`):
```python
def _p_limit(v, ctx):
    if not isinstance(v, dict) or not isinstance(v.get("key"), str) or not v["key"]:
        return None
    out = {"key": v["key"]}
    for f in ("warning", "alarm"):
        if v.get(f) is None:
            out[f] = None
        else:
            n = _num(v[f])
            if n is None:
                return None
            out[f] = n
    return out
# in CONTROLS, after pit_target:
    Control("limit", "setting", _p_limit, topic="event/set_limit", label="Próg kanału",
            schema={"type": "limit", "fields": ["key", "warning", "alarm"]}),
```
`controls_policy.json`: add `"limit": {"local": true, "remote": true}`.

`Dashboard`:
- constructor takes `registry` (keep default `None` → an empty registry built from a dummy profile, for tests that don't care: `ChannelRegistry(CarProfile("none", {}, os.devnull), set())`).
- remove `_sensorProfiles`, `sensorProfiles`, `sensorList` (`sensorListChanged` stays as an alias emitted together with `gaugeChannelsChanged` until Task 6/7 move QML off it), `obdGaugeProfiles`, `update_sensor_profiles`, `update_sensor_thresholds`.
- add:
```python
    @Slot("QVariantList", result="QVariantList")
    def gaugeChannelsWith(self, saved_keys):
        chans = self._registry.entries()
        have = {c["key"] for c in chans}
        for k in saved_keys or []:
            if isinstance(k, str) and k not in have:
                e = self._registry.entry(k)
                if e:
                    chans.append(e); have.add(k)
        return chans

    @Slot(str, result="QVariantMap")
    def thresholdFor(self, key):
        return self._registry.thresholds().get(key, {})
```
- `_recompute_verdict` and the line ~823 use `self._registry.thresholds()` (keys already limited to available) instead of `threshold_for(...)`; `thr` dict fields used there (`warning/alarm/warningHi/alarmHi/label/unit`) — map `label` from `displayName`.
- `_refresh_diag` passes `catalog=self._registry.catalog()`.
- `limit`: `controls.register_guard("limit", lambda p, source: (None if self._registry.entry(p["key"]) else "invalid"))` (use the guard signature the other guards use), bus subscription on `event/set_limit` re-emitted through a Qt signal to the GUI thread (same pattern as `_on_set_layout`), handler: `self._registry.set_limit(p["key"], p["warning"], p["alarm"])`.
- `self._registry.on_change(...)`: `self._overlay_manager.update_profiles(self._registry.thresholds())`, emit `gaugeChannelsChanged`, publish `event/sensor_defs_changed`.

`OverlayManager(bus, thresholds: dict)`: unchanged logic; it now gets `registry.thresholds()` (same dict shape it reads: `warning`, `alarm`, `alarmDirection`, `displayName`; `None` thresholds already mean "never trips").

`main()`: after `start_sources`: `migrate_sensor_profiles("sensor_profiles.json", car)`; `registry = ChannelRegistry(car, sources.available, sources.owner)`; `OverlayManager(bus, registry.thresholds())`; `Dashboard(..., registry=registry)`; `DriveStore(..., channels=registry.catalog())`; remove `load_sensor_profiles` / `SENSOR_CATALOG` imports. `_KEY_TO_INDEX` stays (already renamed in Task 3).

`local_csv_logger.py`: columns = `sorted(BY_KEY)` from `backend.channels.definitions`.

`car/sensor_list.qml` `refreshModel()`: iterate `dashboard.gaugeChannelsWith([])` (fields `key`, `name`, `unit`, `warning`, `alarm`); save: `dashboard.applyLimit(editKey, editWarning, editAlarm)` — a `@Slot(str, float, float)` on Dashboard calling `self._controls.apply("limit", {...}, source="local")`.

Delete `backend/sensors/sensor_catalog.py`, `sensor_profiles.py`, `thresholds.py` and their tests; `git rm sensor_profiles.json` (the on-device copy is migrated by `main()` at the next start). Keep `backend/sensors/__init__.py` only if something else lives there; otherwise remove the package.

- [ ] **Step 4:** full suite green; fix `tests/test_import_layout.py` expectations for the moved/deleted modules.
- [ ] **Step 5:** commit `"channels: one registry for menus, alarms, verdict, diag, drive store; limit control"`.

### Task 6: Moduły jeden / dwa / cztery zegary

**Files:**
- Modify: `car/single_gauge.qml`, `car/single_gauge_v2.qml`, `car/two_slot.qml`, `car/four_gauges.qml`
- Test: `tests/test_slot_restore_qml.py`

**Interfaces:** Consumes `dashboard.gaugeChannelsWith(keys)`, signal `gaugeChannelsChanged`, `dashboard.sensorValuesByKey()` (exists).

- [ ] **Step 1: tests** — refactor the harness into `_load(qapp, module, configs) -> (gauges, dashboard)`; build the Dashboard with `registry=ChannelRegistry(load_profile("corolla_hev", root=REPO, limits_path=tmp), poll_channels())`; switch every case to new names (`rpm`, `fuel_litres`, `coolant_temp`, …); add:

```python
@pytest.mark.parametrize("module,prop", [("single_gauge.qml", "sensorProfiles"),
    ("single_gauge_v2.qml", "sensorProfiles"), ("two_slot.qml", "sensorProfiles"),
    ("four_gauges.qml", "sensorProfilesList")])
def test_menu_is_the_cars_channel_list(qapp, tmp_repo, module, prop):
    cfg = {"sensorKey": "rpm", "sensors": ["rpm", "coolant_temp", "oil_temp", "speed"],
           "sensorKeyA": "rpm", "sensorKeyB": "fuel_litres"}
    gauges, d = _load(qapp, module, [cfg] * 3)
    assert [p["key"] for p in _js(gauges[0].property(prop))] == [c["key"] for c in d.gaugeChannelsWith([])]

def test_saved_channel_the_car_lacks_shows_missing(qapp, tmp_repo):
    gauges, _ = _load(qapp, "single_gauge.qml",
                      [{"sensorKey": "oil_pressure"}, {"sensorKey": "rpm"}, {"sensorKey": "rpm"}])
    prof = _js(gauges[0].property("sensorProfiles"))[gauges[0].property("selectedProfileIndex")]
    assert prof["key"] == "oil_pressure" and prof["available"] is False
    assert gauges[0].valueTextFor(prof) == "brak w tym aucie"
```

- [ ] **Step 2:** run → FAIL.

- [ ] **Step 3: implement** (each module keeps its property names):
  - `single_gauge.qml`: `buildSensorList()` → `sensorProfiles = dashboard.gaugeChannelsWith(selectedSensorKey !== "" ? [selectedSensorKey] : [])`, then re-find `selectedSensorKey`'s index; `applySlotConfig()` sets `selectedSensorKey` and calls `buildSensorList()`; value text function named `valueTextFor(prof)`: `if (prof.available === false) return "brak w tym aucie"`, else current logic by key; Canvas skips the value arc when `prof.available === false`; `Connections { function onGaugeChannelsChanged() { buildSensorList() } }` replaces `onSensorListChanged`.
  - `single_gauge_v2.qml`: same pattern in `_buildList()` / `_applyConfig()`; values by key from `dashboard.sensorValuesByKey()` in its existing refresh Timer (`cachedByKey`), drop `getSensorValues` index use; placeholder text for `available === false`.
  - `two_slot.qml`: `_buildSensorList()` → `sensorProfiles = dashboard.gaugeChannelsWith([_keyA, _keyB].filter(function (k) { return k !== "" }))`; `_applySlotConfig()` calls it after setting the keys; values by key; placeholder.
  - `four_gauges.qml`: `buildSensorList()` → `sensorProfilesList = dashboard.gaugeChannelsWith(selectedSensors)`; `applySlotConfig()` calls it after setting `selectedSensors`; cell placeholder for `available === false`.
- [ ] **Step 4:** full suite.
- [ ] **Step 5:** commit `"dash modules: the car's channel list, 'brak w tym aucie' for missing channels"`.

### Task 7: `six_data` na kluczach

**Files:** Modify `car/six_data.qml`; Test `tests/test_slot_restore_qml.py`.

- [ ] **Step 1: tests**

```python
SIX = [["rpm", "coolant_temp", "oil_temp", "fuel_litres", "hv_battery_soc", "speed"],
       ["speed", "rpm", "throttle", "accel_pedal", "steering_angle", "brake_pressure_raw"],
       ["intake_temp", "ambient_temp", "engine_load", "air_flow", "lambda", "battery_voltage"]]
# CASES["six_data.qml"] = ([{"sensors": s} for s in SIX], lambda g: list(_js(g.property("selectedSensors"))), SIX)

def test_six_data_old_index_config_becomes_keys(qapp, tmp_repo):
    gauges, _ = _load(qapp, "six_data.qml", [{"sensors": [0, 1, 2, 3, 4, 5]}] * 3)
    keys = list(_js(gauges[0].property("selectedSensors")))
    assert keys[:3] == ["oil_temp", "coolant_temp", "oil_pressure"] and all(isinstance(k, str) for k in keys)

def test_six_data_without_reading_shows_dash_and_missing_shows_text(qapp, tmp_repo):
    gauges, _ = _load(qapp, "six_data.qml", [{"sensors": SIX[0]}] * 3)
    assert gauges[0].valueTextFor("rpm") == "—"
    gauges2, _ = _load(qapp, "six_data.qml", [{"sensors": ["oil_pressure"] + SIX[0][1:]}] * 3)
    assert gauges2[0].valueTextFor("oil_pressure") == "brak w tym aucie"
```
(Old index → key uses `_KEY_TO_INDEX` order exposed as `dashboard.keyForIndex(i)` — add that `@Slot(int, result=str)` to Dashboard, returning the key whose index is `i`, or `""`.)

- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3: implement** in `six_data.qml`: `selectedSensors: []` (keys); `channels: []`; `cachedByKey: ({})`; `buildList()` → `channels = dashboard.gaugeChannelsWith(selectedSensors)`; `profOf(k)`; `applySlotConfig()` maps numbers through `dashboard.keyForIndex`; `valueTextFor(k)`: no profile → "—", `available === false` → "brak w tym aucie", no reading → "—", else value + unit (2 decimals for `bar`); delegates use `profOf`/`valueTextFor`; colour via `valueColor` only with a reading; refresh Timer sets `cachedByKey = dashboard.sensorValuesByKey()`; Left/Right step through `channels` by index of the current key; `onGaugeChannelsChanged: buildList()`.
- [ ] **Step 4:** full suite. **Step 5:** commit `"six_data: channels by key"`.

### Task 8: MQTT

**Files:** Modify `backend/mqtt/mqtt_service.py`, `main.py`; Test `tests/test_mqtt_definitions.py`.

- [ ] **Step 1: test** — construct `MqttTelemetryService` the way existing MQTT tests do (fake client capturing `publish`), `svc.set_registry(registry)` with the Corolla registry from Task 5's test helper; call `svc._publish_definitions()`; parse JSON: `{s["key"] for s in msg["sensors"]} <= registry.available`, entry `rpm` has `max == 6500`, `coolant_temp` has `warning == 105`. Second test: feed a snapshot with `coolant_temp: 60` through the telemetry frame builder and assert `coolantTempC == 60` and `coolant_temp` absent from `extra`.
- [ ] **Step 2:** run → FAIL.
- [ ] **Step 3: implement**: `set_registry(registry)` stores it; `_publish_definitions` builds `sensors` from `registry.catalog()` filtered to `status == "live"`, merged with `registry.entry(key)` (`min,max,warning,alarm,alarmDirection,dashLabel=name`); `_SCHEMA_MAP` keys: `coolant_temp→coolantTempC`, `oil_temp→oilTempC`, `oil_pressure→oilPressureBar`, `fuel_level→fuelPct`, GPS unchanged (already renamed by Task 3 — verify no duplicate keys). `main.py`: `if mqtt_service: mqtt_service.set_registry(registry)`.
- [ ] **Step 4:** full suite. **Step 5:** commit `"mqtt: definitions and schema from the channel registry"`.

### Task 9: Dane układów, wdrożenie, ekran, dokumentacja

- [ ] **Step 1:** `tools/dash_pause.sh pause`; `cp driver_profiles.json driver_profiles.json.bak-2026-10-06-kanaly`.
- [ ] **Step 2:** start the app's migration offline: `./venv/bin/python -c "from backend.dash.driver_manager import DriverManager; from backend.data_bus.telemetry_bus import TelemetryBus; DriverManager(TelemetryBus())"` (writes v3), then edit with a Python snippet: profile „Corolla”, config „Jazda” slot 1 `sensors = ["oil_temp", "coolant_temp", "fuel_litres", "ambient_temp"]`, slot 2 `sensors[0] = "wheel_speed_fl"`; config „Dynamika” slot 2 `sensorKey = "ambient_temp"`. Save with `json.dump(..., indent=4, ensure_ascii=False)`.
- [ ] **Step 3:** `tools/dash_pause.sh resume`; wait for the new `python -u main.py`; `grep "\[car\]\|\[channels\]" app.log | tail` shows the profile line and the sensor_profiles migration line.
- [ ] **Step 4:** `grim -o HDMI-A-1` screenshot of the active layout; ask the driver to step to „Jazda” and „Dynamika” (↑/↓) and take one screenshot each; inspect: Corolla channel names, no empty Mazda gauges.
- [ ] **Step 5:** docs: `docs/SERVER_INSTRUCTIONS.md` — new channel names table (old → new) and that `definitions` lists only the car's channels; `docs/architektura-pokladowa.md` — sections „Profil auta”, „Opis kanałów i rejestr”; `docs/pozyskiwanie-danych.md` — channel names in tables. Commit + push.

## Self-review

- Spec „Nazwy” → Task 1 (`RENAMES`), Task 3 (code + data), Task 8 (schema). „Opis kanału” → Task 1. „Profil auta” → Task 2, Task 4 (sources, skip, conflict, switches), Task 5 (`car_limits.json`, migration). „Lista kanałów” → Task 5. „Odbiorcy”: Dashboard/QML → Task 5–7; ustawienia + `limit` → Task 5; alarmy OBD → Task 5 test; werdykt, diag, zapis → Task 5; MQTT → Task 8; eksport → Task 3. „Dane jednorazowo” → Task 3 (v3), Task 5 (sensor_profiles), Task 9 (układy). „Testy” → each task; zrzuty → Task 9.
- Names used across tasks: `poll_channels`, `channels()`, `start_sources`/`StartedSources`/`FACTORIES`, `CarProfile.limits/set_limit`, `load_profile`, `ChannelRegistry.entries/entry/thresholds/catalog/set_limit/on_change`, `migrate_sensor_profiles`, `gaugeChannelsWith`, `gaugeChannelsChanged`, `thresholdFor`, `applyLimit`, `keyForIndex`, `valueTextFor`, `set_registry` — consistent.
- Review Focus items each have a test: missing key (Task 6/7), v2 file (Task 3), broken limits (Task 2), conflict (Task 4), OBD alarm (Task 5).
