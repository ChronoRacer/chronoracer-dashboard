# Podział `main.py` na view modele

Data: 2026-10-19. Status: zrealizowany 2026-10-20 (gałąź viewmodels-split).

Decyzje podjęte przez autora dokumentu bez konsultacji są oznaczone "Mój wybór".

## Po co

`main.py` ma 2871 linii i trzy niezależne rzeczy w środku: klasę `Dashboard`
(1800 linii, 80 property, 62 sloty), klasę `AdminBackend` (640 linii) i funkcję
`main()` (250 linii). Nie da się w nim "rozejrzeć". Nazwy nie mówią, czym te
klasy są: oba obiekty to warstwa między logiką w `backend/` a QML, czyli view
modele, a `AdminBackend` od dawna nie obsługuje żadnego okna admina.

Cel: po refaktorze każdy plik ma jedną klasę o nazwie kończącej się na
`ViewModel`, każdy view model ma jednego, jasno nazwanego klienta w QML, a
`main.py` jest kilkulinijkowym punktem wejścia.

## Cele

- Dwa obiekty QML stają się czterema view modelami, każdy w osobnym pliku pod
  `backend/viewmodels/`.
- `main.py` zawiera tylko wywołanie bootstrapu.
- Zachowanie aplikacji nie zmienia się: te same topiki busa, ten sam payload
  `event/display_state` dla pit wall, te same pliki konfiguracyjne, te same
  okresy timerów.
- Istniejące testy przechodzą po przeniesieniu do podkatalogów. Każdy view
  model ma własny plik testów w `tests/viewmodels/`.

## Nie-cele (osobna robota, później)

- Wyciąganie logiki wyścigu (odliczanie, `race_config.json`, detekcja nowego
  wyścigu) z `RaceInfoViewModel` do modułu bez Qt.
- Skracanie boilerplate'u `invokeMethod` / `_emit_*_changed`.
- Usuwanie property, których QML dziś nie czyta (`gpsSpeed`, `gpsHdop`,
  `replayProgress` itd.). Zostają, bo karmią pit wall albo są zaplanowane.
- Zmiana nazw topików busa, formatu `display_state` ani plików JSON.

## Anty-cele (porażka nawet jeśli "działa")

- View model, który trzyma referencję do innego view modelu i woła jego sloty.
  Dozwolone są tylko funkcje wstrzyknięte w konstruktorze (odczyt albo
  powiadomienie), wypisane w tabeli niżej. Bootstrap nie łączy sygnałów między
  view modelami: każde powiązanie ma być widoczne w konstruktorze.
- Logika domenowa skopiowana między dwa view modele, żeby uniknąć zależności.
- Zmiana zachowania "przy okazji". Każdy commit tego refaktoru ma być
  przeniesieniem kodu, nie poprawką.

## Kształt docelowy

### Pakiet `backend/viewmodels/`

| Plik | Klasa | Nazwa w QML | Klienci QML | Co zawiera (z dzisiejszego `Dashboard` / `AdminBackend`) |
|---|---|---|---|---|
| `dash.py` | `DashViewModel` | `dash` | sześć modułów gauge'ów, `TirePressure.qml`, `DashView.qml` (poziom nawigacji, sekcja, profil) | nawigacja (`LEVEL_*`, `dashboardLevel`, `selectedSection`, `handle_button`, `input_action`, `menu_action`, `report_menu`, `report_ui`), sloty i moduły, menu gauge'a, profile kierowcy i konfiguracje, limity kanałów, wartości sensorów (`sensorValues`, `sensorValuesByKey`, `getSensorAvailable`, `gaugeChannelsWith`, `keyForIndex`, `thresholdFor`), paliwo (`fuelMain`, `fuelAux`), widok (`currentView`, `set_view`, stop detector), tryb nocny, `editable`, `set_remote_router`, publikacja `event/display_state`, status łącza w całości (`signalStrength`, `serverConnected`, `networkName`, `update_network_status`, `set_kafka_service`, `_refresh_link`, timer sieci i timer linku), timer 42 ms (`update_data` bez części alarmowej) |
| `alerts.py` | `AlertsViewModel` | `alerts` | `DashView.qml` | ostrzeżenia (`activeWarnings`, `isWarningActive`, `check_warnings`, `acknowledge_warning`, `cycle_warnings`), alarmy, flagi i overlay (`activeFlagOverlay`, `hasFlagOverlay`, `acknowledge_flag`), przejęcie (`takeoverState`, `takeoverAckFlash`, `_ack_expired_takeover`), inbox (`inbox`, `inbox_mark_done`, `clear_inbox`, `post_driver_message`, `ack_pending`), werdykt (`verdictLevel`, `verdictText`, `verdictKey`, `_recompute_verdict`), `stopChecklist` i `pitStopSecs` (okno zjazdu nad inboxem), własny timer odświeżania alarmów |
| `gps.py` | `GpsViewModel` | `gps` | `MapSlot.qml` | pozycja i fix (`currentLat`, `currentLon`, `gpsFix`, `gpsQuality`, `gpsSats`, `gpsHdop`, `gpsSpeed`, `gpsHeading`, `gpsAltitude`), dystans i delta, okrążenia i sektory (`lapCount`, `lastLapTime`, `bestLapTime`, `currentLapTime`, `currentSector`, `lastSectorTime`, `gpsLapTimes`, `gpsLastCrossings`), replay (`replayActive`, `replayProgress`, `getSessionFiles`, `startReplay`, `stopReplay`, `ReplayService`), handlery `_on_gps_*`, `_on_lap_completed`, `_on_race_started`, `_on_sector_crossed`, `_on_crossing_debug`, `_on_replay_*` |
| `race_info.py` | `RaceInfoViewModel` | `raceInfo` | `RaceInfo.qml` | cały dzisiejszy `AdminBackend` bez zmian w logice; sygnał `adminStateChanged` zmienia nazwę na `raceInfoChanged` |

`DashView` w `frontend/DashWindow.qml` ma `id: dashView`, bo id `dash` przesłaniałoby context property `dash`.

Helpery modułowe z `main.py`:

- `_KEY_TO_INDEX`, `_N_SENSOR_SLOTS`, `_qml_thresholds`, `_sensor_stale_after`,
  `_ID_TO_LEGACY_INDEX`, `LEVEL_*`, `_TAKEOVER_BLOCKING_LEVELS` idą do
  `backend/viewmodels/dash.py` (albo tam, gdzie wyląduje jedyny użytkownik, jeśli
  jest nim `alerts.py`).
- `_parse_lap_seconds`, `_parse_signed_seconds` idą do
  `backend/timing/parse.py`. Mój wybór: to parsery czasu okrążenia, nie Qt.
- `_clear_qt_location_cache` idzie do bootstrapu.

### Zależności między view modelami

Jedyne dozwolone powiązania, wszystkie jako funkcje przekazane w konstruktorze:

| Kto | Co dostaje | Po co |
|---|---|---|
| `DashViewModel` | `alerts_snapshot: Callable[[], dict]` | `event/display_state` potrzebuje `verdict` i `takeover`. `AlertsViewModel` wystawia metodę `snapshot()` zwracającą oba. |
| `DashViewModel` | `stint_started: Callable[[], bool]` | stop detector (auto-wejście w "zjazd") pyta, czy stint trwa. Dziś `_stint_started_provider`. |
| `RaceInfoViewModel` | `fuel: Callable[[], float]`, `lap_times: Callable[[], list]` | jak dziś `fuel_provider` / `lap_times_provider`, tylko źródłem jest `DashViewModel.fuelMain` i `GpsViewModel.gpsLapTimes`. |
| `AlertsViewModel` | `dashboard_level: Callable[[], int]` | `takeover_ok_consumes` sprawdza, czy kierowca nawiguje po slocie (`_TAKEOVER_BLOCKING_LEVELS`). |
| `AlertsViewModel` | `request_display_publish: Callable[[], None]` | Pięć miejsc w alarmach (`acknowledge_flag`, `_ack_expired_takeover`, `inbox_mark_done`, nowa flaga w `check_warnings`, zmiana werdyktu) woła dziś `_schedule_display_publish`. Wołają dokładnie te same miejsca, nic więcej, żeby `seq` w `display_state` rósł tak samo jak dziś. |
| `AlertsViewModel` | `active_profile: Callable[[], str]` | `post_driver_message` podpisuje wiadomość nazwą profilu. |
| `DashViewModel` | `consume_button: Callable[[str], bool]`, `recall_warning_pending: Callable[[], bool]`, `recall_warning: Callable[[], None]` | Łańcuch potwierdzeń OK/Cancel (patrz niżej) i gałąź "Down przywołuje potwierdzone ostrzeżenie" w `handle_button` / `input_action`. Dopisane przy planowaniu: przywołanie dzieje się po `buttonPressed.emit`, więc nie mieści się w `consume_button`. |
| `DashViewModel` | `on_stop_entered: Callable[[], None]` | Stop detector po wejściu w "zjazd" powiadamia `AlertsViewModel`, który zapisuje czas wejścia i emituje `inboxChanged` (dziś `_stop_entered_ts` i emisja siedzą w `update_data`). Okno `stopChecklist` jest w `AlertsViewModel`, bo liczy się nad `inbox`. |

Komunikacja w drugą stronę, która dziś idzie przez bus (`event/inbox_clear`,
`event/race_started`, `event/set_view`), zostaje na busie.

Jeśli w trakcie przenoszenia wyjdzie piąte powiązanie, wykonawca dopisuje je do
tej tabeli zamiast omijać przez bus albo duplikację.

### `handle_button` i łańcuch potwierdzeń

`handle_button` (135 linii) i `input_action` zostają w `DashViewModel`.
Pierwsze ~60 linii `handle_button` to łańcuch "co OK/Cancel/Down potwierdza
najpierw": aktywne ostrzeżenie, flaga, przejęcie, przywołanie potwierdzonego
ostrzeżenia. Wszystko, co ten łańcuch czyta i zapisuje, należy do
`AlertsViewModel`.

Mój wybór (autor dokumentu): łańcuch przechodzi w całości do
`AlertsViewModel.consume_button(button: str) -> bool`. `handle_button` woła go
jako pierwszy krok przez wstrzyknięte `consume_button: Callable[[str], bool]`
i jeśli dostanie `True`, kończy. `AlertsViewModel` używa do tego swojego
`dashboard_level`. `_TAKEOVER_BLOCKING_LEVELS` przenosi się do `alerts.py`,
a testy `test_down_still_recalls_an_acknowledged_warning` i
`test_ack_pending_with_an_alarm` do `tests/viewmodels/test_alerts.py`.

### Timery

Dzisiejszy tick 42 ms (`update_data`) robi sześć rzeczy. Po podziale każdy
view model ma własne `QTimer` z dzisiejszymi okresami:

- `DashViewModel`, 42 ms: wartości sensorów, dostępność, stop detector
  (po "enter" woła `on_stop_entered`).
- `AlertsViewModel`, 42 ms: `overlay_manager.tick()`, `check_warnings`,
  werdykt co 0,5 s, wygaszanie ack flash. Osobno timer sieci jak dziś.
- `GpsViewModel`, 42 ms: `currentLapTime` z `time.monotonic()`.
- `RaceInfoViewModel`, 100 ms: jak dziś.

Kolejność w jednym ticku nie ma znaczenia dla wyniku (każdy fragment czyta
własny stan albo `state_store`). Jeśli wykonawca znajdzie miejsce, gdzie ma,
zgłasza to zamiast zgadywać.

### Bootstrap

`backend/app/bootstrap.py` z funkcją `run(argv) -> int` dostaje całą
dzisiejszą treść `main()`: budowę serwisów, cztery view modele, `build_menu`,
kontekst QML, ekran, inputy, cleanup, SIGTERM. `main.py`:

```python
import sys
from backend.app.bootstrap import run

if __name__ == "__main__":
    sys.exit(run(sys.argv))
```

Kontekst QML po zmianie: `dash`, `alerts`, `gps`, `raceInfo`, `menu`, `timing`.
Nazwy `dashboard` i `admin` znikają. Prywatne pola wpisywane dziś z zewnątrz
(`dashboard._appEngine`, `dashboard._replay_service`,
`dashboard._stint_started_provider`) stają się argumentami konstruktora albo
jawnymi setterami.

### Ścieżki plików

`AdminBackend` liczy ścieżkę `race_config.json` względem `__file__`, czyli dziś
katalogu aplikacji. Po przeprowadzce do `backend/viewmodels/` ta sama linia
wskazywałaby inny katalog. `RaceInfoViewModel` dostaje `root: str` w
konstruktorze (bootstrap już ma `root`) i liczy ścieżkę od niego. To samo
sprawdzić dla każdego `os.path.dirname(__file__)` w przenoszonym kodzie.

`backend/app/bootstrap.py` eksponuje `ROOT` (katalog aplikacji), z którego korzystają testy.

### QML

Osiem plików w `frontend/dash/` i `RaceInfo.qml` zmieniają prefiksy:
`dashboard.X` na `dash.X`, `alerts.X` albo `gps.X` według tabeli,
`admin.X` na `raceInfo.X`. `DashWindow.qml` ma dziś niezacommitowane zmiany;
wykonawca sprawdza je przed dotknięciem pliku.

### Adaptery i reszta backendu

`backend/app/dashboard_ports.py` i `backend/app/wiring.py` biorą dziś jeden
obiekt `dashboard`. Po zmianie `build_menu` dostaje `dash` i `alerts` osobno
(`activeWarnings` i `post_driver_message` są w `alerts`, reszta w `dash`).
Docstringi wspominające `main.Dashboard` do poprawienia.

### Testy

Analogicznie do `tests/kafka/`: podkatalogi z `__init__.py`.

| Dziś | Po |
|---|---|
| `tests/test_dashboard_controls.py` | `tests/viewmodels/test_dash_controls.py` |
| `tests/test_dash_legacy_index.py` | `tests/viewmodels/test_dash_legacy_index.py` |
| `tests/test_slot_restore_qml.py` | `tests/viewmodels/test_dash_slot_restore_qml.py` |
| `tests/test_dashboard_ports.py` | `tests/app/test_dashboard_ports.py` |
| `tests/test_main_wiring.py` | `tests/app/test_bootstrap.py` |
| `tests/test_review_fixes.py` (też importuje `main.Dashboard`) | rozdzielić wg tego, który view model testuje każdy przypadek |
| nowe | `tests/viewmodels/test_alerts.py`, `test_gps.py`, `test_race_info.py` |

Nowe testy sprawdzają minimum: konstruktor z atrapą busa, jeden handler z busa
ustawia property i emituje sygnał, jedna funkcja wstrzyknięta jest wołana.
Testy, które dziś montują cały `Dashboard`, po podziale montują tylko
potrzebny view model.

## Kolejność pracy (sugestia, wykonawca może zmienić)

1. `RaceInfoViewModel`: przeniesienie `AdminBackend` 1:1, zmiana nazwy
   sygnału, `root` w konstruktorze, `RaceInfo.qml`, testy. Najmniej splecione,
   dobre na rozgrzewkę.
2. Bootstrap: `main()` do `backend/app/bootstrap.py`, `main.py` do trzech linii.
3. `GpsViewModel`: wyciąć GPS, okrążenia, replay z `Dashboard`.
4. `AlertsViewModel`: wyciąć alarmy, flagi, inbox, werdykt, sieć.
5. Reszta `Dashboard` zmienia nazwę na `DashViewModel` i przenosi się do
   `backend/viewmodels/dash.py`. Usunięcie starych nazw z QML i adapterów.
6. Przeniesienie testów do podkatalogów, usunięcie `main.py` z importów.

Po każdym kroku: pełny `pytest` zielony i aplikacja startuje.

## Weryfikacja końcowa

- `pytest` bez błędów.
- `grep -rn "dashboard\.\|admin\." frontend` nie zwraca nic poza ewentualnym
  `menu`/`timing`.
- `grep -rn "import main\|from main" tests backend` nie zwraca nic.
- `wc -l main.py` poniżej 15.
- Aplikacja startuje, `event/display_state` ma ten sam zestaw kluczy co przed
  zmianą (porównać jeden wydruk przed i po).

## Zostawione wykonawcy

- Dokładny przydział metod pomocniczych (`_capture_current_slots`,
  `_restore_sensor_keys`, `_current_ui_state`) między `dash.py` a resztą. Reguła:
  idzie tam, gdzie ma jedynego wołającego.
- Czy `AlertsViewModel.snapshot()` zwraca słownik, czy dwa osobne gettery.
- Nazwy plików testów poza tymi w tabeli.
- `_sensor_stale_after` i jego dwie stałe idą do `backend/channels/stale.py`
  jako `sensor_stale_after(key)` (rozstrzygnięte przy planowaniu).
- Docstringi w `backend/app/ports.py`, `controls/commands.py`,
  `stint/stopdetect.py`, `dash/ack_flash.py`, `dash/display_state.py`,
  `menu/bridge.py`, które wspominają `main.Dashboard`.
