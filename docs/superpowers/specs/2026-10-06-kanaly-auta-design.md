# Kanały auta: menu zegarów pokazuje tylko to, co auto podaje

Data: 2026-10-06 · gałąź `refactor/backend-layout` · obrazek zaakceptowany przez kierowcę:
`docs/design/kanaly-corolli.html` (https://claude.ai/artifact/2kHpvUc88r9U5bJj9QoJhb)

## Cel

W Corolli menu zegara pokazuje dziś 42 kanały, w tym 15 z Mazdy (puste w tym aucie) i 4 powtórki
tej samej wielkości pod podobną nazwą. Po zmianie menu każdego modułu pokazuje tylko kanały, które
podają działające źródła danych (w Corolli: 27), pogrupowane. Skale i progi pasują do auta.
Zapisane układy nie mają pustych zegarów.

Kryteria sukcesu:
- w Corolli żaden moduł nie oferuje kanału, którego nic nie publikuje;
- żadna wielkość nie występuje w menu dwa razy;
- wszystkie 5 modułów z kanałami (jeden zegar, jeden kanał 3 style, dwa, cztery, sześć) korzysta
  z tej samej listy;
- po podpięciu nowego źródła (np. odbiornik TPMS) jego kanały pojawiają się bez zmian w ekranach.

## Stan dziś (z kodu)

- Moduły budują menu z dwóch list: `dashboard.sensorList` (rejestr `sensor_profiles.json`: czujniki
  analogowe/Pico Mazdy, opony TPMS, symulator) i `dashboard.obdGaugeProfiles()`
  (`OBD_GAUGE_PROFILES` w `sensor_catalog.py`: OBD Mazdy i Corolli).
- **Tylko `single_gauge` i `four_gauges` sklejają obie listy.** `single_gauge_v2`, `two_slot`
  i `six_data` biorą wyłącznie `sensorList`, czyli w Corolli oferują same kanały Mazdy.
- `six_data` trzyma kanały jako numery indeksów rejestru, choć profile v2 zapisują już klucze
  (`_migrate_v1_to_v2` zamienia indeksy na klucze), więc z kluczami ten moduł dziś nie działa.
- `OBD_GAUGE_PROFILES` ma skale „tuned for the 2007 MX-5 NC”; RPM 0–7500, alarm 6800/7200.
- Ta sama pełna lista idzie do werdyktu na pasku (`_recompute_verdict`) i do serwera (`definitions`
  w MQTT).

## Projekt

### 1. Źródła ogłaszają swoje kanały

Każda usługa źródła danych ma metodę `channels() -> set[str]`: klucze, które publikuje, gdy działa.

| źródło | `channels()` |
|---|---|
| `ToyotaPollService` | klucze wynikające z tabel `FAST` + `SLOW` (funkcja modułowa `poll_channels()`, liczona z dekoderów raz przy imporcie; dekodery uśredniające zerowane po wyliczeniu) |
| `CANService` (Pico) | klucze rejestru o źródle `analog`/`front`/`rear`, **tylko gdy interfejs CAN istnieje** (python-can dostępny i `can0` obecny) |
| `TPMSService` | `tire_pressure_*`, **tylko gdy `rtl_433` jest zainstalowany** |
| `SimSensorService` | `simulated_temp` (startuje tylko przy `SIM_SENSOR_ENABLED=1`) |
| `RaceBoxService` | `gps_*` (dziś poza menu zegarów; ogłasza dla kompletności) |

`main()` zbiera `channels()` ze wszystkich uruchomionych usług w jeden zbiór i przekazuje go do
`Dashboard.set_available_channels(keys)` oraz do `MqttTelemetryService`. Zbiór liczony raz przy
starcie (sprzęt w aucie nie zmienia się w trakcie jazdy).

### 2. Jedna lista kanałów dla wszystkich modułów

Nowy moduł `backend/sensors/channels.py`:
- `gauge_channels(available, car) -> list[dict]`: wpisy z rejestru i z `OBD_GAUGE_PROFILES` w
  jednym kształcie (`key, name, unit, min, warning, alarm, max, alarmDirection, sensorIndex,
  byKey, group`), **tylko klucze z `available`**, z nadpisaniami progów dla `car`,
  posortowane wg grupy, potem w kolejności katalogu.
- Grupy (pole `group` w katalogu): Kierowca, Prędkość i dynamika, Temperatury, Silnik,
  Hybryda i paliwo. Klucz bez grupy trafia na koniec.

`Dashboard` wystawia ją jako właściwość QML `gaugeChannels`. Moduły `single_gauge`,
`single_gauge_v2`, `two_slot`, `four_gauges` i `six_data` budują menu wyłącznie z `gaugeChannels`.
`sensorList` i `obdGaugeProfiles()` zostają dla pozostałych użytkowników (rejestr w ustawieniach,
migracja v1).

`six_data` przechodzi na klucze: `selectedSensors` to lista 6 kluczy, wartości po kluczu
(`sensorValuesByKey`), jak w `four_gauges`. Stare zapisy z indeksami zamieniane na klucze przy
wczytaniu (ta sama mapa co w `_migrate_v1_to_v2`).

Nagłówki grup w samym menu (rysowane w QML): nie w tej zmianie. Teraz tylko kolejność wg grup.

### 3. Progi i skale dla auta

`sensor_catalog.py` dostaje `CAR_GAUGE_OVERRIDES = {"corolla_hev": {...}}`, nakładane w
`gauge_channels` i w `threshold_for` (werdykt i alarmy korzystają z tych samych liczb):
- `obd_rpm`: 0–6500, bez alarmu (limit obrotów Corolli niepotwierdzony);
- `obd_vehicle_speed`, `wheel_speed_*`: max 200 km/h;
- reszta bez zmian (Coolant 105/113, Oil 120/130, Intake 60/70).

Alarmy na ekranie (`OverlayManager`) dostają te same nadpisania, żeby czerwony znacznik na zegarze
i alarm pełnoekranowy nie rozjechały się.

### 4. Zapisany kanał, którego auto nie podaje

- Mapa odpowiedników w katalogu: `water_temperature→obd_coolant_temp`,
  `oil_temperature→obd_oil_temp`, `ambient_temperature→obd_ambient_temp`,
  `brake_pressure→brake_pressure_raw`. Przy wczytaniu układu, jeśli zapisany klucz jest
  niedostępny, a jego odpowiednik dostępny, slot pokazuje odpowiednik, a przy najbliższym zapisie
  układu zapisze się odpowiednik.
- Klucz niedostępny i bez odpowiednika: zegar pokazuje nazwę kanału i napis **„brak w tym aucie”**.
  Zapis zostaje nietknięty (wróci, gdy źródło się pojawi).

### 5. Jednorazowa poprawka układów Corolli (dane, nie kod)

W `driver_profiles.json`, profil „Corolla”:
- „Jazda”, środkowy moduł: `oil_pressure→obd_oil_temp`, `water_temperature→obd_coolant_temp`,
  `tire_pressure_fl→fuel_litres`, `ambient_temperature→obd_ambient_temp`;
- „Jazda”, prawy moduł: pierwsze `wheel_speed_rl→wheel_speed_fl` (koło FL brakowało, RL dwa razy);
- „Dynamika”, prawy zegar: `ambient_temperature→obd_ambient_temp`.

Plik ma lokalne zmiany z aplikacji; edycja w działającym pliku przy zatrzymanej aplikacji,
z kopią zapasową obok.

### 6. Na zewnątrz

- Werdykt na pasku (`_recompute_verdict`) liczy tylko kanały z `available`.
- `definitions` w MQTT wysyła tylko kanały z `available`, z nadpisaniami progów auta. MQTT jest
  wyłączone; zmiana ma znaczenie, gdy zostanie włączone.

## Testy

- `channels()` Corolli == klucze z `FAST`+`SLOW`; każdy z nich jest w katalogu i ma grupę.
- `gauge_channels` dla Corolli: 27 kluczy, żadnego z Mazdy, żadnej pary z mapy odpowiedników,
  kolejność grup; z TPMS w `available` pojawiają się opony.
- Nadpisania: RPM w Corolli 0–6500 bez alarmu; w `threshold_for` i w alarmach to samo.
- QML (harness z `tests/test_slot_restore_qml.py`): każdy z 5 modułów ma w menu dokładnie
  `gaugeChannels`; `six_data` pokazuje kanały po kluczach; slot z niedostępnym kluczem bez
  odpowiednika pokazuje „brak w tym aucie”; slot z `ambient_temperature` pokazuje `obd_ambient_temp`.
- Pełny zestaw testów zielony; na koniec zrzut ekranu z auta (Pi) dla „Jazdy” i „Dynamiki”.

## Poza zakresem

- Tworzenie, usuwanie i nazywanie układów, menu główne (issue #3).
- Nagłówki grup w menu zegara.
- Nowe bloki z Corolli, kalibracje.
- Sprawdzanie na żywo, czy Pico/TPMS się pojawiły w trakcie jazdy (lista liczona przy starcie).
