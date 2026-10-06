# Kanały auta — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Menu każdego modułu zegara pokazuje tylko kanały, które podają działające źródła danych aktualnego auta, pogrupowane, ze skalami dla tego auta; zapisane kanały z Mazdy są zamieniane na odpowiedniki albo oznaczane „brak w tym aucie”.

**Architecture:** Każda usługa źródła ma `channels() -> set[str]`; `main()` sumuje je i przekazuje do `Dashboard.set_available_channels(keys, car)`. Nowy `backend/sensors/channels.py` buduje jedną listę kanałów (rejestr + OBD, filtr, grupy, nadpisania auta), którą `Dashboard` wystawia QML-owi jako `gaugeChannelsWith(savedKeys)`; wszystkie 5 modułów z kanałami korzysta wyłącznie z niej.

**Tech Stack:** Python 3.11, PySide6 6.8 (QML), pytest (offscreen).

**Spec:** `docs/superpowers/specs/2026-10-06-kanaly-auta-design.md` (obrazek: `docs/design/kanaly-corolli.html`)

## Global Constraints

- Corolla: `car == "corolla_hev"` (`config.CAR_PROFILE`).
- Corolla w menu: dokładnie 27 kanałów (klucze z `FAST`+`SLOW` z gauge-profilem).
- Odpowiedniki: `water_temperature→obd_coolant_temp`, `oil_temperature→obd_oil_temp`, `ambient_temperature→obd_ambient_temp`, `brake_pressure→brake_pressure_raw`.
- Corolla: `obd_rpm` 0–6500 bez alarmu; `obd_vehicle_speed`, `wheel_speed_*` max 200.
- Grupy w kolejności: Kierowca, Prędkość i dynamika, Temperatury, Silnik, Hybryda i paliwo.
- Napis dla niedostępnego kanału: „brak w tym aucie”.
- `backend/` nie importuje `config`; auto przekazywane parametrem.
- Testy: `./venv/bin/python -m pytest -q` (offscreen z `tests/conftest.py`).

## Review Focus

- Zapisany klucz niedostępny i bez odpowiednika (np. `oil_pressure`): moduł nie może się wysypać ani przeskoczyć na RPM; ma pokazać nazwę + „brak w tym aucie”. Test w Task 4 i Task 5.
- Lista pusta (żadne źródło nic nie ogłasza, np. brak adaptera przy starcie — `channels()` Corolli jest statyczne, więc lista nie jest pusta; ale `available=set()` nie może wywalić modułów). Test w Task 1 i Task 4.
- `six_data` ze starym zapisem indeksów `[0,1,2,3,4,5]`: zamiana na klucze, bez wyjątku. Test w Task 5.
- Pomiar wartości w `six_data` po kluczu, gdy kanał nie ma jeszcze odczytu: „—”, nie 0. Test w Task 5.
- Nadpisania auta nie zmieniają profili dla innego auta (`car=None` → wartości bazowe). Test w Task 1.

---

### Task 1: Katalog i `channels.py`

**Files:**
- Modify: `backend/sensors/sensor_catalog.py` (dodać `GAUGE_GROUPS`, `EQUIVALENTS`, `CAR_GAUGE_OVERRIDES`; `obd_gauge_profiles(car=None)`)
- Create: `backend/sensors/channels.py`
- Test: `tests/test_channels.py`

**Interfaces:**
- Produces: `obd_gauge_profiles(car: str | None = None) -> list[dict]`; `gauge_channels(available: set[str], car: str | None, registry: list[dict]) -> list[dict]` (wpis: `key,name,unit,min,warning,alarm,max,alarmDirection,sensorIndex,byKey,group,available`); `resolve_key(key: str, available: set[str]) -> str`; `channel_info(key: str, car, registry) -> dict | None` (wpis jak wyżej z `available=False`).

- [ ] **Step 1: failing tests**

```python
# tests/test_channels.py
from backend.sensors.channels import gauge_channels, resolve_key, channel_info
from backend.sensors.sensor_catalog import obd_gauge_profiles, GAUGE_GROUPS, EQUIVALENTS
from backend.sensors.sensor_profiles import get_sensor_list_for_qml
from backend.data_sources.toyota_poll_service import poll_channels

REG = get_sensor_list_for_qml()

def test_corolla_menu_has_only_corolla_channels_in_group_order():
    ch = gauge_channels(poll_channels(), "corolla_hev", REG)
    keys = [c["key"] for c in ch]
    assert len(keys) == 27 and len(set(keys)) == 27
    assert not {"oil_pressure", "water_temperature", "ambient_temperature", "brake_pressure", "obd_map"} & set(keys)
    order = [g for g, _ in GAUGE_GROUPS]
    assert [order.index(c["group"]) for c in ch] == sorted(order.index(c["group"]) for c in ch)

def test_no_equivalent_pair_is_listed_twice():
    keys = {c["key"] for c in gauge_channels(poll_channels() | {"water_temperature"}, "corolla_hev", REG)}
    for old, new in EQUIVALENTS.items():
        assert not (old in keys and new in keys)

def test_tpms_appears_when_its_source_is_available():
    keys = {c["key"] for c in gauge_channels(poll_channels() | {"tire_pressure_fl"}, "corolla_hev", REG)}
    assert "tire_pressure_fl" in keys

def test_empty_available_gives_empty_list():
    assert gauge_channels(set(), "corolla_hev", REG) == []

def test_corolla_rpm_override_and_base_untouched():
    rpm = {p["key"]: p for p in obd_gauge_profiles("corolla_hev")}["obd_rpm"]
    assert (rpm["max"], rpm["warning"] >= 1e8, rpm["alarm"] >= 1e8) == (6500, True, True)
    assert {p["key"]: p for p in obd_gauge_profiles()}["obd_rpm"]["alarm"] == 7200
    assert {p["key"]: p for p in obd_gauge_profiles("corolla_hev")}["wheel_speed_fl"]["max"] == 200

def test_resolve_key_uses_equivalent_only_when_needed():
    av = poll_channels()
    assert resolve_key("ambient_temperature", av) == "obd_ambient_temp"
    assert resolve_key("ambient_temperature", av | {"ambient_temperature"}) == "ambient_temperature"
    assert resolve_key("oil_pressure", av) == "oil_pressure"

def test_channel_info_marks_unavailable():
    info = channel_info("oil_pressure", "corolla_hev", REG)
    assert info["available"] is False and info["name"] == "Oil Pressure"
    assert channel_info("no_such_key", "corolla_hev", REG) is None
```

- [ ] **Step 2: run, expect ImportError** — `./venv/bin/python -m pytest -q tests/test_channels.py`

- [ ] **Step 3: implement**

In `sensor_catalog.py` after `OBD_GAUGE_PROFILES`:

```python
# Menu order: group, then the order listed here. Keys missing here go last ("Inne").
GAUGE_GROUPS = [
    ("Kierowca", ["steering_angle", "steering_torque_raw", "obd_accel_pos", "obd_throttle_pos",
                  "brake_pressure_raw", "brake_pressure"]),
    ("Prędkość i dynamika", ["obd_vehicle_speed", "wheel_speed_fl", "wheel_speed_fr",
                             "wheel_speed_rl", "wheel_speed_rr", "accel_long", "accel_lat"]),
    ("Temperatury", ["obd_coolant_temp", "obd_oil_temp", "obd_intake_temp", "obd_ambient_temp",
                     "water_temperature", "oil_temperature", "ambient_temperature",
                     "brake_temp_fl", "brake_temp_fr", "brake_temp_rl", "brake_temp_rr", "simulated_temp"]),
    ("Silnik", ["obd_rpm", "obd_engine_load", "obd_maf", "obd_timing_adv", "obd_short_fuel_trim",
                "obd_long_fuel_trim", "obd_lambda_o2", "obd_baro", "obd_map", "oil_pressure"]),
    ("Hybryda i paliwo", ["hv_battery_soc", "fuel_litres", "obd_module_voltage",
                          "tire_pressure_fl", "tire_pressure_fr", "tire_pressure_rl", "tire_pressure_rr"]),
]

# Same quantity from an add-on sensor (old) and from the car itself (new): the
# car's channel wins when the add-on one has no source.
EQUIVALENTS = {
    "water_temperature":   "obd_coolant_temp",
    "oil_temperature":     "obd_oil_temp",
    "ambient_temperature": "obd_ambient_temp",
    "brake_pressure":      "brake_pressure_raw",
}

# Per-car scale/threshold changes on top of OBD_GAUGE_PROFILES (tuned for the MX-5).
CAR_GAUGE_OVERRIDES = {
    "corolla_hev": {
        "obd_rpm": {"max": 6500, "warning": _NA, "alarm": _NA},   # rev limit not confirmed yet
        **{k: {"max": 200} for k in ("obd_vehicle_speed", "wheel_speed_fl", "wheel_speed_fr",
                                     "wheel_speed_rl", "wheel_speed_rr")},
    },
}
```

Replace `obd_gauge_profiles()`:

```python
def obd_gauge_profiles(car: str | None = None) -> list[dict]:
    """Gauge-able OBD channels, with `car`'s overrides applied. Each entry
    carries sensorIndex=-1 and byKey=True so QML pulls its value by key."""
    over = CAR_GAUGE_OVERRIDES.get(car or "", {})
    return [
        {**p, **over.get(p["key"], {}), "displayName": p["name"], "sensorIndex": -1, "byKey": True}
        for p in OBD_GAUGE_PROFILES
    ]
```

Create `backend/sensors/channels.py`:

```python
"""
channels.py — the one channel list every gauge module offers: registry sensors
(sensor_profiles.json) and OBD gauge profiles, limited to the keys the running
data sources publish, in menu-group order, with the car's scale overrides.
"""
from backend.sensors.sensor_catalog import EQUIVALENTS, GAUGE_GROUPS, obd_gauge_profiles

_ORDER = {k: (gi, ki) for gi, (_, keys) in enumerate(GAUGE_GROUPS) for ki, k in enumerate(keys)}
_GROUP = {k: g for g, keys in GAUGE_GROUPS for k in keys}
_LAST = (len(GAUGE_GROUPS), 0)


def _all(car, registry) -> list[dict]:
    out = [{"key": s["key"], "name": s["displayName"], "unit": s["unit"], "min": s["min"],
            "warning": s["warning"], "alarm": s["alarm"], "max": s["max"],
            "alarmDirection": s["alarmDirection"], "sensorIndex": s["sensorIndex"], "byKey": False}
           for s in registry]
    seen = {e["key"] for e in out}
    out += [{"key": p["key"], "name": p["name"], "unit": p["unit"], "min": p["min"],
             "warning": p["warning"], "alarm": p["alarm"], "max": p["max"],
             "alarmDirection": p["alarmDirection"], "sensorIndex": -1, "byKey": True}
            for p in obd_gauge_profiles(car) if p["key"] not in seen]
    for e in out:
        e["group"] = _GROUP.get(e["key"], "Inne")
    return out


def gauge_channels(available: set, car, registry: list) -> list[dict]:
    chans = [dict(e, available=True) for e in _all(car, registry) if e["key"] in available]
    keys = {e["key"] for e in chans}
    chans = [e for e in chans if EQUIVALENTS.get(e["key"]) not in keys]   # car's own channel wins
    return sorted(chans, key=lambda e: _ORDER.get(e["key"], _LAST))


def resolve_key(key: str, available: set) -> str:
    alt = EQUIVALENTS.get(key)
    return alt if key not in available and alt in available else key


def channel_info(key: str, car, registry: list):
    for e in _all(car, registry):
        if e["key"] == key:
            return dict(e, available=False)
    return None
```

In `toyota_poll_service.py` (after `SLOW`):

```python
def poll_channels() -> set:
    """Every bus key FAST + SLOW can publish (decoders run on a dummy reply)."""
    keys = set()
    for _, _, _, dec in FAST + SLOW:
        keys |= set(dec([0] * 32).keys())
        reset = getattr(dec, "reset", None)
        if reset:
            reset()
    return keys
```

- [ ] **Step 4: run tests** — PASS; then full suite.
- [ ] **Step 5: commit** — `git commit -m "channels: one filtered, grouped channel list with per-car gauge overrides"`

### Task 2: Źródła ogłaszają kanały, `main()` je zbiera

**Files:**
- Modify: `backend/data_sources/toyota_poll_service.py` (`ToyotaPollService.channels`), `tpms_service.py`, `sim_sensor_service.py`, `can_service.py`, `racebox_service.py`, `main.py` (blok startu źródeł)
- Test: `tests/test_source_channels.py`

**Interfaces:**
- Consumes: `poll_channels()` (Task 1)
- Produces: `<Service>.channels() -> set[str]`; `main()` woła `dashboard.set_available_channels(keys, config.CAR_PROFILE)` (Task 3) i przekazuje `available_channels=keys` do `MqttTelemetryService` (Task 6).

- [ ] **Step 1: failing tests**

```python
# tests/test_source_channels.py
import shutil
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.toyota_poll_service import ToyotaPollService, poll_channels
from backend.data_sources.tpms_service import TPMSService
from backend.data_sources.sim_sensor_service import SimSensorService
from backend.data_sources.racebox_service import RaceBoxService
from backend.data_sources import can_service

def test_toyota_announces_its_poll_tables():
    assert ToyotaPollService(TelemetryBus(), "").channels() == poll_channels()
    assert "fuel_litres" in poll_channels() and "steering_angle" in poll_channels()

def test_tpms_announces_tyres_only_with_rtl433(monkeypatch):
    svc = TPMSService(TelemetryBus(), [], {})
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert svc.channels() == set()
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/bin/rtl_433")
    assert svc.channels() == {"tire_pressure_fl", "tire_pressure_fr", "tire_pressure_rl", "tire_pressure_rr"}

def test_sim_and_racebox():
    assert SimSensorService(TelemetryBus()).channels() == {"simulated_temp"}
    assert "gps_speed" in RaceBoxService(TelemetryBus()).channels()

def test_can_announces_nothing_without_interface(monkeypatch):
    svc = can_service.CANService(TelemetryBus(), "can_does_not_exist", 500000)
    assert svc.channels() == set()
```

- [ ] **Step 2: run, expect AttributeError `channels`**

- [ ] **Step 3: implement**

`ToyotaPollService`:
```python
    def channels(self) -> set:
        return poll_channels()
```
`TPMSService` (`import shutil` at top):
```python
    def channels(self) -> set:
        """Tyre keys, only if rtl_433 can run at all (else _run gives up at once)."""
        if not shutil.which("rtl_433"):
            return set()
        return {f"tire_pressure_{w}" for w in ("fl", "fr", "rl", "rr")}
```
`SimSensorService`:
```python
    def channels(self) -> set:
        return {KEY}
```
`RaceBoxService`:
```python
    def channels(self) -> set:
        return {"gps_latitude", "gps_longitude", "gps_speed", "gps_heading", "gps_altitude",
                "gps_fix_quality", "gps_hdop", "gps_sats"}
```
`CANService` (`import os` at top):
```python
    def channels(self) -> set:
        """Pico keys, only when python-can is installed and the interface exists."""
        if not _CAN_AVAILABLE or not os.path.exists(f"/sys/class/net/{self._interface}"):
            return set()
        keys = set()
        for dec in _DECODERS.values():
            keys |= set(dec(bytes(8)).keys())
        return keys
```
`main.py`, after `obd_service.start()` and the sim block (before the QML engine):
```python
    # Channels the running sources publish — the gauge menus and the server
    # definitions offer exactly these (docs/superpowers/specs/2026-10-06-kanaly-auta-design.md).
    available_channels = set()
    for svc in (obd_service, tpms_service, can_service, sim_sensor, racebox_service):
        if svc is not None:
            available_channels |= svc.channels()
    print(f"[channels] {len(available_channels)} available for {config.CAR_PROFILE}")
```
and after `dashboard.set_controls(controls)`:
```python
    dashboard.set_available_channels(available_channels, config.CAR_PROFILE)
```
(MQTT is constructed earlier; Task 6 moves the hand-over to `mqtt_service.set_available_channels(...)` called here too.)

- [ ] **Step 4: run tests** — PASS (main.py exercised in Task 3/7)
- [ ] **Step 5: commit** — `git commit -m "sources: announce the channels they publish"`

### Task 3: `Dashboard`: dostępne kanały, lista dla QML, progi auta

**Files:**
- Modify: `main.py` (`Dashboard`: `set_available_channels`, `gaugeChannelsWith`, `resolveChannel`, `gaugeChannelsChanged`; `obdGaugeProfiles`, `thresholdFor`, `_recompute_verdict` i linia ~823 z `self._car`)
- Test: `tests/test_dashboard_channels.py`

**Interfaces:**
- Consumes: Task 1 (`gauge_channels`, `resolve_key`, `channel_info`, `obd_gauge_profiles(car)`)
- Produces (QML): `dashboard.gaugeChannelsWith(savedKeys: list) -> list` — `gaugeChannels` plus a `available:false` entry for each saved key not in it (after `resolveChannel`); `dashboard.resolveChannel(key) -> str`; signal `gaugeChannelsChanged`.

- [ ] **Step 1: failing tests**

```python
# tests/test_dashboard_channels.py
import main
from backend.dash.chart_service import ChartDataService
from backend.dash.driver_manager import DriverManager
from backend.dash.overlay_manager import OverlayManager
from backend.data_bus.state_store import StateStore
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.data_sources.toyota_poll_service import poll_channels
from backend.sensors.sensor_profiles import load_sensor_profiles

def _dash(qapp):
    bus = TelemetryBus()
    d = main.Dashboard(bus, StateStore(bus), OverlayManager(bus, load_sensor_profiles()),
                       DriverManager(bus), ChartDataService(bus))
    d.set_available_channels(poll_channels(), "corolla_hev")
    return d

def test_list_is_corolla_only_and_saved_missing_key_is_appended(qapp, tmp_repo):
    d = _dash(qapp)
    base = d.gaugeChannelsWith([])
    assert len(base) == 27
    withmiss = d.gaugeChannelsWith(["oil_pressure", "ambient_temperature"])
    assert withmiss[-1]["key"] == "oil_pressure" and withmiss[-1]["available"] is False
    assert len(withmiss) == 28            # ambient_temperature resolves to obd_ambient_temp

def test_resolve_and_thresholds_use_the_car(qapp, tmp_repo):
    d = _dash(qapp)
    assert d.resolveChannel("water_temperature") == "obd_coolant_temp"
    assert d.thresholdFor("obd_rpm")["max"] == 6500
    assert {p["key"]: p for p in d.obdGaugeProfiles()}["obd_rpm"]["max"] == 6500

def test_before_sources_are_known_the_list_is_empty_not_broken(qapp, tmp_repo):
    bus = TelemetryBus()
    d = main.Dashboard(bus, StateStore(bus), OverlayManager(bus, load_sensor_profiles()),
                       DriverManager(bus), ChartDataService(bus))
    assert d.gaugeChannelsWith(["obd_rpm"])[0]["available"] is False
```

- [ ] **Step 2: run, expect AttributeError**

- [ ] **Step 3: implement** in `Dashboard`:

```python
    gaugeChannelsChanged = Signal()          # with the other Signal declarations

    # in __init__, next to self._sensorList:
        self._available_channels: set = set()
        self._car = None

    def set_available_channels(self, keys, car) -> None:
        """Keys the running data sources publish (main() collects channels())."""
        self._available_channels = set(keys)
        self._car = car
        self.gaugeChannelsChanged.emit()

    @Slot("QVariantList", result="QVariantList")
    def gaugeChannelsWith(self, saved_keys):
        """The menu list every gauge module offers, plus an available:false
        entry per saved key the car can't give (shown "brak w tym aucie")."""
        from backend.sensors.channels import channel_info, gauge_channels, resolve_key
        chans = gauge_channels(self._available_channels, self._car, self._sensorList)
        have = {c["key"] for c in chans}
        for k in saved_keys or []:
            k = resolve_key(str(k), self._available_channels)
            if k not in have:
                info = channel_info(k, self._car, self._sensorList)
                if info:
                    chans.append(info)
                    have.add(k)
        return chans

    @Slot(str, result=str)
    def resolveChannel(self, key):
        from backend.sensors.channels import resolve_key
        return resolve_key(key, self._available_channels)
```

Pass the car to every `obd_gauge_profiles()` call in `main.py` (`obdGaugeProfiles`, `thresholdFor`, `_recompute_verdict`, line ~823): `obd_gauge_profiles(self._car)`. In `_recompute_verdict` iterate only available keys:

```python
        for key in (set(self._sensorProfiles) | {p["key"] for p in obd}) & self._available_channels:
```

- [ ] **Step 4: run tests + full suite** (existing verdict tests construct Dashboard without `set_available_channels`; if one fails because the verdict now sees no channels, set `d.set_available_channels({...}, None)` in that test's fixture with the keys it uses).
- [ ] **Step 5: commit** — `git commit -m "dash: menu list = the running sources' channels, car scale overrides"`

### Task 4: Moduły jedno/dwa/cztery zegary korzystają z jednej listy

**Files:**
- Modify: `car/single_gauge.qml`, `car/single_gauge_v2.qml`, `car/two_slot.qml`, `car/four_gauges.qml`
- Test: `tests/test_slot_restore_qml.py` (rozszerzyć)

**Interfaces:**
- Consumes: `dashboard.gaugeChannelsWith(keys)`, `dashboard.resolveChannel(key)`, `gaugeChannelsChanged` (Task 3). Each entry: `key,name,unit,min,warning,alarm,max,alarmDirection,sensorIndex,byKey,group,available`.

- [ ] **Step 1: extend tests** — in the harness fixture call `d.set_available_channels(poll_channels(), "corolla_hev")` before creating QML; change `CASES` so `single_gauge_v2` and `two_slot` use OBD keys (`obd_rpm`, `fuel_litres`, `obd_coolant_temp`; pairs `("obd_rpm","fuel_litres")` …) and add:

```python
def _menu_keys(g, prop):
    return [p["key"] for p in _js(g.property(prop))]

@pytest.mark.parametrize("module,prop", [("single_gauge.qml", "sensorProfiles"),
    ("single_gauge_v2.qml", "sensorProfiles"), ("two_slot.qml", "sensorProfiles"),
    ("four_gauges.qml", "sensorProfilesList")])
def test_menu_is_the_cars_channel_list(qapp, tmp_repo, module, prop):
    gauges, d = _load(qapp, module, [{"sensorKey": "obd_rpm", "sensors": FOUR[0],
                                      "sensorKeyA": "obd_rpm", "sensorKeyB": "fuel_litres"}] * 3)
    assert _menu_keys(gauges[0], prop) == [c["key"] for c in d.gaugeChannelsWith([])]

def test_saved_mazda_channel_shows_equivalent_or_missing(qapp, tmp_repo):
    gauges, _ = _load(qapp, "single_gauge.qml", [{"sensorKey": "ambient_temperature"},
                                                 {"sensorKey": "oil_pressure"}, {"sensorKey": "obd_rpm"}])
    assert _single(gauges[0]) == "obd_ambient_temp"
    prof = _js(gauges[1].property("sensorProfiles"))[gauges[1].property("selectedProfileIndex")]
    assert prof["key"] == "oil_pressure" and prof["available"] is False
```

(Refactor the existing test body into `_load(qapp, module, configs) -> (gauges, dashboard)` so all tests share it.)

- [ ] **Step 2: run, expect failures** (menus still built from `sensorList`).

- [ ] **Step 3: implement** — in each module replace the list-building function body with one call, keeping the property name the module already uses:

`single_gauge.qml` `buildSensorList()`:
```qml
    function buildSensorList() {
        sensorProfiles = dashboard.gaugeChannelsWith(selectedSensorKey !== "" ? [selectedSensorKey] : [])
        if (selectedSensorKey !== "") {
            for (var j = 0; j < sensorProfiles.length; j++)
                if (sensorProfiles[j].key === selectedSensorKey) { selectedProfileIndex = j; return }
        }
    }
```
and `applySlotConfig()` starts with `var key = dashboard.resolveChannel(cfg.config.sensorKey || "")`, sets `selectedSensorKey = key`, then calls `buildSensorList()` (which also appends the missing entry). Add to its `Connections`: `function onGaugeChannelsChanged() { buildSensorList() }`. Value text: when `prof.available === false` show `"brak w tym aucie"` instead of the value (in `valueTextFor`/`hasValueForProf`: `if (prof.available === false) return "brak w tym aucie"`), and the Canvas draws only the scale arc (no value arc).

`single_gauge_v2.qml` `_buildList()` — same pattern with its `selectedSensorKey`; `_applyConfig()` resolves via `dashboard.resolveChannel`; value pulled by key when `prof.byKey` (`dashboard.sensorValuesByKey()[prof.key]`, as `single_gauge` does) — add a `cachedByKey` property refreshed in its existing value Timer.

`two_slot.qml` `_buildSensorList()`:
```qml
    function _buildSensorList() {
        sensorProfiles = dashboard.gaugeChannelsWith([_keyA, _keyB].filter(function (k) { return k !== "" }))
        _resolveIndices()
    }
```
`_applySlotConfig()` resolves both keys via `dashboard.resolveChannel` and calls `_buildSensorList()`; value lookup by key for `byKey` entries as above; `available === false` shows the placeholder text.

`four_gauges.qml` `buildSensorList()`:
```qml
    function buildSensorList() {
        sensorProfilesList = dashboard.gaugeChannelsWith(selectedSensors)
    }
```
`applySlotConfig()` maps `cfg.config.sensors` through `dashboard.resolveChannel` and then calls `buildSensorList()`; cell shows placeholder when `prof.available === false`.

Each module: `function onGaugeChannelsChanged() { <its build function>() }` in its `Connections`.

- [ ] **Step 4: run tests + full suite**
- [ ] **Step 5: commit** — `git commit -m "dash modules: one channel list, Mazda keys resolve or show 'brak w tym aucie'"`

### Task 5: `six_data` na kluczach

**Files:**
- Modify: `car/six_data.qml`
- Test: `tests/test_slot_restore_qml.py`

**Interfaces:** Consumes Task 3/4 API.

- [ ] **Step 1: tests** — replace the `six_data` case with keys and add the legacy-index case:

```python
    "six_data.qml": ([{"sensors": s} for s in SIX], lambda g: list(_js(g.property("selectedSensors"))), SIX),
# SIX = [["obd_rpm","obd_coolant_temp","obd_oil_temp","fuel_litres","hv_battery_soc","obd_vehicle_speed"], …] ×3 different

def test_six_data_old_index_config_becomes_keys(qapp, tmp_repo):
    gauges, _ = _load(qapp, "six_data.qml", [{"sensors": [0, 1, 2, 3, 4, 5]}] * 3)
    keys = list(_js(gauges[0].property("selectedSensors")))
    assert keys[1] == "obd_coolant_temp"          # index 1 = water_temperature → equivalent
    assert all(isinstance(k, str) for k in keys)

def test_six_data_value_without_reading_is_dash(qapp, tmp_repo):
    gauges, _ = _load(qapp, "six_data.qml", [{"sensors": SIX[0]}] * 3)
    assert gauges[0].valueTextFor("obd_rpm") == "—"
```

- [ ] **Step 2: run, expect failures.**

- [ ] **Step 3: implement** in `six_data.qml`:
  - `property var selectedSensors: []` (keys); `property var channels: []`; `property var cachedByKey: ({})`.
  - `function buildList() { channels = dashboard.gaugeChannelsWith(selectedSensors) }`, `function profOf(k)` (search `channels` by key).
  - `applySlotConfig()`: if `cfg.config.sensors` has 6 entries, map each: number → `dashboard.sensorList` entry with that `sensorIndex` → its `key`; then `dashboard.resolveChannel(k)`; assign `selectedSensors`, call `buildList()`.
  - `function valueTextFor(k)`: `var p = profOf(k); if (!p) return "—"; if (p.available === false) return "brak w tym aucie"; var v = cachedByKey[k]; if (v === undefined) return "—"; return (p.unit === "bar" ? v.toFixed(2) : Math.round(v).toString()) + (p.unit ? " " + p.unit : "")`.
  - Row delegate and menu delegate use `profOf(root.selectedSensors[index])` and `valueTextFor`, colour from `valueColor` only when `cachedByKey[k] !== undefined`.
  - Value Timer: `cachedByKey = dashboard.sensorValuesByKey()`.
  - Left/Right in the menu step through `channels` (index of current key ±1, wrap) instead of `sensorList.length`.
  - `Connections`: `onGaugeChannelsChanged: buildList()`.
- [ ] **Step 4: run tests + full suite**
- [ ] **Step 5: commit** — `git commit -m "six_data: channels by key, the car's list"`

### Task 6: MQTT `definitions` tylko z dostępnymi kanałami

**Files:**
- Modify: `backend/mqtt/mqtt_service.py` (`set_available_channels(keys, car)`, filtr i `OBD_GAUGE_PROFILES` → `obd_gauge_profiles(car)` w `_publish_definitions`), `main.py` (wywołanie)
- Test: `tests/test_mqtt_commands.py` lub nowy `tests/test_mqtt_definitions.py`

- [ ] **Step 1: test** — build `MqttTelemetryService` as the existing MQTT tests do (fake client), call `set_available_channels(poll_channels(), "corolla_hev")`, trigger `_publish_definitions()`, parse the published JSON: every `sensors[].key` is in `poll_channels()`, `obd_rpm` has `max == 6500`.
- [ ] **Step 2: run, expect failure.**
- [ ] **Step 3: implement**:

```python
    def set_available_channels(self, keys, car) -> None:
        self._available = set(keys)
        self._car = car
```
(`__init__`: `self._available = None; self._car = None`.) In `_publish_definitions`: `sensors = [s for s in definitions_payload() if self._available is None or s["key"] in self._available]` and `obd_profs = {o["key"]: o for o in obd_gauge_profiles(self._car)}`. `main.py` after `dashboard.set_available_channels(...)`: `if mqtt_service: mqtt_service.set_available_channels(available_channels, config.CAR_PROFILE)`.
- [ ] **Step 4: tests + full suite**
- [ ] **Step 5: commit** — `git commit -m "mqtt: definitions list only the car's channels"`

### Task 7: Dane układów Corolli, wdrożenie, sprawdzenie na ekranie

**Files:**
- Modify (data, not committed if the file is the app's working copy): `driver_profiles.json` w `~/dashboard_app_corolla`
- Modify: `docs/pozyskiwanie-danych.md` (krótka sekcja „Menu kanałów”), `docs/architektura-pokladowa.md` (wzmianka o `channels.py`)

- [ ] **Step 1:** `tools/dash_pause.sh pause`; kopia `driver_profiles.json.bak-2026-10-06`.
- [ ] **Step 2:** edycja skryptem Pythona (load JSON → zmiany ze spec §5 → dump z `indent=4`, `ensure_ascii=False`): „Jazda” slot 1 `sensors = ["obd_oil_temp","obd_coolant_temp","fuel_litres","obd_ambient_temp"]`, slot 2 `sensors[0] = "wheel_speed_fl"`; „Dynamika” slot 2 `sensorKey = "obd_ambient_temp"`.
- [ ] **Step 3:** `tools/dash_pause.sh resume`; poczekać na start; log zawiera `[channels] 35 available for corolla_hev` (27 gauge + 8 GPS; liczba z logu wpisać do raportu, nie zgadywać).
- [ ] **Step 4:** zrzut ekranu (`grim -o HDMI-A-1`) dla „Dynamiki”; przełączyć układy strzałkami (lub `controls.apply("layout", …)` przez bus nie jest dostępne z zewnątrz — użyć klawiatury kierowcy lub poprosić kierowcę) i zrzut „Jazdy”; obejrzeć oba.
- [ ] **Step 5:** docs; commit + push.

## Self-review

- Spec §1 → Task 2; §2 → Task 1, 3, 4, 5; §3 → Task 1, 3 (alarmy pełnoekranowe: `OverlayManager` zna tylko rejestr `sensor_profiles.json`, nie kanały OBD, więc nadpisania RPM nie mają tam czego zmieniać — odnotować w raporcie); §4 → Task 1 (`resolve_key`, `channel_info`), 3, 4, 5; §5 → Task 7; §6 → Task 3 (werdykt), Task 6 (MQTT). Testy ze spec → Task 1, 3, 4, 5; zrzut ekranu → Task 7.
- Nazwy: `gauge_channels`, `resolve_key`, `channel_info`, `poll_channels`, `channels()`, `set_available_channels`, `gaugeChannelsWith`, `resolveChannel`, `gaugeChannelsChanged` — spójne we wszystkich zadaniach.
