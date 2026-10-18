# Profile aut i kanały

Data: 2026-10-06 · gałąź `refactor/backend-layout` · zaakceptowane przez kierowcę:
- menu i układy: `docs/design/kanaly-corolli.html` (https://claude.ai/artifact/2kHpvUc88r9U5bJj9QoJhb)
- struktura (wariant A): `docs/design/struktura-aut.html` (https://claude.ai/artifact/BrVmKVy8i8nrQHHUwTS46z)

Zastępuje wcześniejszą wersję tej specyfikacji (z `EQUIVALENTS`, `GAUGE_GROUPS`,
`CAR_GAUGE_OVERRIDES`), odrzuconą przez kierowcę: tabele odpowiedników i „poprawki na wierzch
progów Mazdy” łatały skutki, a nie przyczynę.

## Cel

1. **Jedna nazwa na wielkość.** Kanał nazywa się tym, czym jest (`coolant_temp`), a nie tym,
   skąd przyszedł (`obd_coolant_temp`, `water_temperature`).
2. **Jeden opis kanału.** Nazwa, krótka nazwa na zegar, jednostka, grupa, skala ogólna i kierunek
   alarmu w jednym miejscu, zamiast dzisiejszych trzech (`CATALOG`, `OBD_GAUGE_PROFILES`,
   `sensor_profiles.json`).
3. **Profil auta.** Plik na auto: które źródła danych uruchomić i jakie są limity tego silnika.
   Brak limitu = brak alarmu i skala ogólna.
4. **Menu = to, co auto podaje.** Każde źródło ogłasza swoje kanały; menu wszystkich modułów,
   alarmy, werdykt na pasku i definicje dla serwera obejmują tylko kanały uruchomionych źródeł.

Ekran ma wyglądać jak na zaakceptowanym obrazku „Kanały Corolli”: 27 kanałów Corolli, pogrupowane,
bez Mazdy i bez powtórek; zapisany kanał, którego auto nie ma, pokazuje „brak w tym aucie”.

## Nazwy (wariant A)

| dziś | po zmianie |
|---|---|
| `obd_coolant_temp`, `water_temperature` | `coolant_temp` |
| `obd_oil_temp`, `oil_temperature` | `oil_temp` |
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

Bez zmian: `steering_angle`, `steering_torque_raw`, `wheel_speed_*`, `accel_long`, `accel_lat`,
`brake_switch`, `brake_pressure` (bary, Mazda), `brake_pressure_raw` (Corolla, bez jednostki, do
kalibracji), `hv_battery_soc`, `fuel_litres`, `fuel_level` (Pico, %), `oil_pressure`,
`brake_temp_*`, `tire_pressure_*`, `gps_*`, `simulated_temp`, kanały Pico (`cabin_temperature` …).

Kanały, których dziś nie ma w żadnym źródle ani opisie (`obd_map`, `obd_fuel_status`), znikają.

Stare nazwy tłumaczy jedna mapa `RENAMES` (stara → nowa) w `backend/channels/definitions.py`,
używana tylko do: migracji `driver_profiles.json` (v2 → v3), migracji `sensor_profiles.json`
(zachowanie progów ustawionych przez kierowcę) i eksportu starych nagrań (`tools/drive_export.py`).
Działająca aplikacja nigdzie indziej jej nie używa.

## Opis kanału: `backend/channels/definitions.py`

```python
Channel = {"key", "label", "short", "unit", "group", "min", "max", "direction", "gauge"}
```
- `label`: pełna nazwa (lista ustawień, serwer); `short`: nazwa na zegarze (dzisiejsze `name`).
- `group`: Kierowca · Prędkość i dynamika · Temperatury · Silnik · Hybryda i paliwo · Opony ·
  GPS · Pico · Testy. Kolejność w `CHANNELS` = kolejność w menu w ramach grupy.
- `min`/`max`: skala ogólna; `direction`: `"high"`/`"low"` (alarm w górę / w dół).
- `gauge`: czy kanał nadaje się na zegar (False dla GPS lat/lng, przełączników, kanałów
  tekstowych) — tylko `gauge=True` trafiają do menu zegarów.
- Bez progów: progi należą do auta.

`CATALOG`, `OBD_GAUGE_PROFILES`, `BY_KEY`, `DEFAULT_SENSOR_PROFILES` i `sensor_profiles.json` znikają;
ich czytelnicy przechodzą na `definitions` + profil auta. Indeksy tablicy wartości
(`_KEY_TO_INDEX`, `getSensorValues`) zostają dla `tire_pressure.qml`, z nowymi nazwami.

## Profil auta: `cars/<auto>.json` + `backend/cars/profile.py`

```json
{
  "name": "Toyota Corolla 2.0 Hybrid 2023",
  "sources": [{"type": "toyota_poll", "port": "auto"}, {"type": "racebox"}],
  "limits": {
    "rpm": {"max": 6500},
    "speed": {"max": 200}, "wheel_speed_fl": {"max": 200}, "...": "...",
    "coolant_temp": {"warning": 105, "alarm": 113},
    "oil_temp": {"warning": 120, "alarm": 130},
    "intake_temp": {"warning": 60, "alarm": 70},
    "fuel_litres": {"max": 45}
  }
}
```
- `sources[].type`: `toyota_poll`, `racebox`, `tpms_rtl433`, `pico_can`, `sim`. Typ nieznany
  (np. `mx5_can_sniff`, `analog_addons` w `cars/mx5_nc.json`) → wpis w logu, źródło pominięte,
  aplikacja działa dalej. `"skip": [klucze]` wyłącza kanały danego źródła.
- Każda usługa źródła ma `channels() -> set[str]`. Profil sumuje kanały uruchomionych źródeł
  (po `skip`). Jeśli dwa źródła podają ten sam kanał, wygrywa pierwsze na liście; drugie dostaje
  go w `skip` automatycznie i trafia to do logu.
- `limits[key]`: dowolne z `min`, `max`, `warning`, `alarm`, `warningHi`, `alarmHi`, `direction`
  nakładane na opis kanału. Brak `warning`/`alarm` = brak alarmu.
- Zmiany progów z ekranu albo zdalnie zapisywane w `car_limits.json` (plik stanu, w
  `.gitignore`, klucz = nazwa auta), nakładanym na `limits` z pliku profilu.
- `config.CAR_PROFILE` wybiera plik (`corolla_hev` → `cars/corolla_hev.json`); brak pliku →
  błąd startu z jasnym komunikatem w logu (bez cichego zgadywania auta).
- `RACEBOX_ENABLED=0` / `SIM_SENSOR_ENABLED=0` dalej wyłączają odpowiednie źródło niezależnie
  od profilu (przełączniki na czas testów).

## Lista kanałów dla odbiorców: `backend/channels/registry.py`

`ChannelRegistry(profile)`:
- `available` — kanały uruchomionych źródeł;
- `entries()` — kanały `gauge=True` z `available`, w kolejności grup, każdy jako słownik
  `{key, name (=short), label, unit, min, max, warning, alarm, warningHi, alarmHi,
  alarmDirection, group, byKey: True, sensorIndex, available: True}` z limitami auta;
- `entry(key)` — taki słownik dla dowolnego znanego klucza (`available: False`, gdy auto go nie
  podaje), `None` dla nieznanego;
- `thresholds()` — `{key: {...}}` dla alarmów (`OverlayManager`) i werdyktu;
- `set_limit(key, warning, alarm)` — zapis do `car_limits.json`, odświeżenie odbiorców.

## Odbiorcy

- **Dashboard (QML):** `gaugeChannelsWith(savedKeys)` = `entries()` + wpisy `available: False` dla
  zapisanych kluczy spoza listy. `sensorProfiles`/`sensorList`/`obdGaugeProfiles()` zastąpione;
  `thresholdFor(key)` z rejestru. Sygnał `gaugeChannelsChanged`.
- **Moduły:** `single_gauge`, `single_gauge_v2`, `two_slot`, `four_gauges`, `six_data` budują menu
  wyłącznie z `gaugeChannelsWith`; wartości po kluczu (`sensorValuesByKey`); `available: False`
  → nazwa kanału i „brak w tym aucie”. `six_data` przechodzi z indeksów na klucze.
- **Ustawienia (`sensor_list.qml`):** lista = `entries()`; edycja progu → `controls.apply("limit", …)`.
- **Alarmy (`OverlayManager`):** progi z `thresholds()` — od teraz alarmują też kanały OBD
  (np. płyn chłodzący Corolli 113 °C), czego dziś nie robią.
- **Werdykt na pasku:** tylko `available`, progi z rejestru.
- **MQTT:** `definitions` = kanały `available` z opisem i limitami; `_SCHEMA_MAP` na nowe nazwy
  (`coolant_temp→coolantTempC`, `oil_temp→oilTempC`, `oil_pressure→oilPressureBar`,
  `fuel_level→fuelPct`, `gps_*` bez zmian). MQTT pozostaje wyłączone.
- **Sterowanie:** nowa kontrolka `limit` (`{"key", "warning", "alarm"}`, lokalnie i zdalnie,
  polityka jak inne ustawienia) zamiast bezpośredniego `update_sensor_thresholds`.
- **Zapis jazdy:** nowe nagrania z nowymi nazwami; stare zostają bez zmian, `drive_export.py`
  tłumaczy stare nazwy przez `RENAMES`.

## Dane jednorazowo

- `driver_profiles.json`: migracja v2 → v3 (nazwy kluczy w `sensorKey`, `sensors`,
  `sensorKeyA/B`) w `DriverManager`; plus poprawki układów Corolli z obrazka: „Jazda” środek
  `[oil_temp, coolant_temp, fuel_litres, ambient_temp]`, „Jazda” prawy pierwszy `wheel_speed_fl`,
  „Dynamika” prawy `ambient_temp`.
- `sensor_profiles.json`: progi różne od dawnych domyślnych przenoszone do `car_limits.json`
  (z nowymi nazwami), plik usuwany z repo.

## Testy

- Opisy: każdy klucz z `channels()` Corolli ma opis; brak duplikatów kluczy; `RENAMES` nie
  wskazuje na nieistniejące klucze.
- Profil: Corolla startuje `toyota_poll` + `racebox`; `mx5_nc.json` ładuje się, nieznane typy
  w logu; `skip` i konflikt dwóch źródeł; `car_limits.json` nadpisuje limity; brak pliku profilu
  → czytelny błąd.
- Rejestr: Corolla `entries()` = 27 kluczy, kolejność grup, RPM 0–6500 bez alarmu, coolant
  105/113; z TPMS w źródłach pojawiają się opony.
- Migracje: v2→v3 układów; `sensor_profiles.json` → `car_limits.json`; eksport starego nagrania.
- QML (harness `tests/test_slot_restore_qml.py`): menu każdego z 5 modułów = lista rejestru;
  zapisany `oil_pressure` → „brak w tym aucie”; `six_data` po kluczach i ze starego zapisu indeksów.
- Alarm: `coolant_temp = 114` w Corolli → alarm krytyczny.
- MQTT: `definitions` tylko z kanałami Corolli, `coolant_temp` → `coolantTempC` w telemetrii.
- Kontrolka `limit`: lokalnie i zdalnie zapisuje próg, zły klucz → `invalid`.
- Cały zestaw zielony; zrzuty ekranu „Jazdy” i „Dynamiki” na Pi.

## Poza zakresem

- Przywrócenie źródeł Mazdy (`mx5_can_sniff`, `analog_addons`) — profil Mazdy pokazuje strukturę.
- Tworzenie/usuwanie/nazywanie układów, menu główne (#3), nagłówki grup w menu.
- Nowe bloki Corolli, kalibracje, odczyt fabrycznych czujników ciśnienia opon.
