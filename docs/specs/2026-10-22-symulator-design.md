# Symulator: auto na biurku, panel na laptopie

Data: 2026-10-22. Status: projekt, do zaplanowania.

Decyzje podjęte przez autora dokumentu bez konsultacji są oznaczone "Mój wybór".

## Po co

Pipeline auto → szyna → Kafka → Chronoracer da się dziś sprawdzić tylko z
Corollą pod ręką. Chcemy go testować bez auta: na biurku, z Pi (komputer
pokładowy) i laptopem w jednej sieci wifi. Na Pi działa dashboard z danymi z
symulacji, na laptopie agent z Kafką odbiera to, co dashboard wysyła, a
osobny panel w przeglądarce laptopa steruje symulacją.

Trzy rzeczy, które test ma umożliwić:

1. **Zegary jak w aucie.** Wszystkie kanały, które dziś daje Corolla (i więcej:
   wszystkie z `backend/channels/definitions.py`), żeby każdy kafelek miał co
   pokazać. Tryby Jazda i Wyścig działają normalnie; w Wyścigu z wybranym torem
   auto "jedzie" po tym torze i pomiar okrążeń liczy bramki naprawdę.
2. **Sterowanie wartościami z zewnątrz.** Przejęcie dowolnego kanału ręcznie,
   przesunięcie o stały offset, dodanie szumu, jedno kliknięcie "nad próg", żeby
   odpalić ostrzeżenie albo alarm na zegarach.
3. **Obciążenie.** Tempo generowania od tempa prawdziwego auta w górę, żeby
   zobaczyć, ile udźwignie szyna, zapis lokalny i uplink Kafki.

## Cele

- Nowy profil auta `cars/symulator.json` z jednym źródłem typu `sim`. Wybiera
  się je na ekranie Samochód jak każde auto; restart; od tej chwili reszta
  aplikacji (zegary, alarmy, sesje, drive store, Kafka) nie wie, że to nie
  auto.
- Źródło `sim` publikuje te same topiki co prawdziwe źródła: `sensor/<klucz>`
  dla każdego kanału czujnikowego z `CHANNELS` (60 kanałów: wszystkie poza
  pięcioma wyjściami pomiaru okrążeń `gps_lap_distance`,
  `gps_session_distance`, `gps_delta_best`, `gps_predicted_time`,
  `gps_track_progress`, które publikuje `BusTimingSink`), `sensor/gps_*`,
  `event/gps_fix`, `event/gps_sample` (dokładnie jak `bus_updates()` RaceBoxa)
  i `event/obd_status`.
- Wartości wynikają z **wirtualnego kierowcy jadącego po torze**, nie z losowania
  (§ Generator). Prędkość, obroty, pedał, hamulec, kąt kierownicy, przeciążenia,
  prędkości kół i GPS są ze sobą spójne; temperatury, paliwo i bateria mają
  prostą fizykę; reszta faluje wokół typowych wartości.
- Panel w przeglądarce (strona serwowana z Pi, § Panel) z czterema grupami:
  tempo generowania, jazda po torze, awarie, tabela kanałów. Plus zakładka
  "Jak to działa" z opisem generatora na samej stronie.
- Panel i symulator rozmawiają przez **jedno małe JSON API** po HTTP, tak żeby
  tę samą stronę dało się później hostować gdzie indziej (na dashu, w
  infrastrukturalnym dashboardzie Chronoracera) bez zmiany symulatora.
- Testy bez Qt i bez sieci: generator, kierowca, wyliczenia kanałów, awarie,
  API (przez `http.client` do serwera na porcie 0).

## Nie-cele (osobna robota, później)

- Dryf wartości w czasie ("+1 °C na minutę"). Kierowca projektu: nie teraz.
- Odtwarzanie nagranych jazd (jest `ReplayService` dla GPS; nie ruszamy).
- Symulowanie TPMS jako osobnego źródła, modemu 4G, pit-wallu.
- Sterowanie symulatorem z klawiatury dashu albo z menu. Panel jest na laptopie;
  przeniesienie go na dash to później, dlatego API jest rozdzielone od strony.
- Uwierzytelnianie panelu. To narzędzie testowe w sieci lokalnej (§ Ograniczenia).
- Zmiany w Kafce, batcherze, drive store. Jeśli test obciążenia pokaże wąskie
  gardło, to osobna decyzja.
- Jakiekolwiek zabezpieczanie uplinku przed danymi z symulacji. Dane mają być
  sztuczne, po to jest symulator; testujemy na lokalnym brokerze
  (`chronoracer/core/dev-only/dev-docker`, `KAFKA_SECURITY=plaintext`).
  Kontrakt (`chronoracer/docs/component-kafka.md`): temat `data`, klucz = id
  czujnika (≤ 12 znaków ASCII, `kafka_id` z `definitions.py`), treść = Avro
  `SensorBatch {sensor_id, timestamp ns, readings[{delta ≤ 2 s, value}]}`;
  żadnego identyfikatora auta, Kafka jest tworzona na jeden wyścig. Symulator
  nie zmienia w tym nic: Kafka widzi takie same paczki jak z Corolli.

## Anty-cele (porażka nawet jeśli "działa")

- Symulator, o którym wie cokolwiek poza `backend/cars/sources.py`, bootstrapem
  i własnym pakietem. Żaden `if car == "symulator"` w zegarach, Kafce, sesjach.
- Panel, który liczy cokolwiek sam. Strona tylko pokazuje stan z API i wysyła
  zmiany; cała logika jest w procesie dashu. Inaczej nie przeniesiemy jej.
- Tempo (Hz), które zmienia jazdę. Zmiana Hz zmienia tylko, jak gęsto
  próbkujemy stan kierowcy; auto jedzie tak samo przy 6 Hz i 500 Hz.
- Wartości ręczne, offset lub szum, które przeżywają restart bez wiedzy
  operatora. Stan symulatora żyje w RAM; "Zapisz scenariusz" to jawny zapis
  do pliku (§ Panel).
- Profil symulatora wybrany przez przypadek na torze. Nazwa w menu ma mówić
  wprost "Symulator (biurko)".

## Ograniczenia

- Pi jest bez okna przeglądarki i ma tylko klawiaturę; stąd panel na laptopie.
- Zależności: żadnych nowych. Serwer HTTP na `http.server.ThreadingHTTPServer`
  ze standardowej biblioteki; strona to jeden plik HTML bez kroku budowania.
- Sieć: Pi i laptop w jednym wifi. Serwer nasłuchuje na `0.0.0.0`, port z
  konfiguracji. Bez uwierzytelniania; to świadoma decyzja dla narzędzia
  testowego w sieci lokalnej, zapisana w `config.py` przy opcji.
- Szyna woła subskrybentów synchronicznie na wątku publikującego. StateStore
  i batcher Kafki liczą się na nim; drive store i `RAW_SAMPLE_LOG` tylko
  wrzucają próbkę do własnej kolejki (ograniczonej do 200 000, dalej licznik
  `dropped`) i zapisują na własnych wątkach, przy czym drive store zapisuje
  niezmienioną wartość najwyżej raz na sekundę, więc powtórzone próbki z "×N"
  i "burst" widzi w pełni tylko Kafka. Panel pokazuje liczniki `dropped` obu
  rekorderów i czy są włączone (§ API `/api/state.recording`); do testu samej
  Kafki operator wyłącza zapis (`DRIVE_STORE_ENABLED=0`, `RAW_SAMPLE_LOG=0`).
- Pomiar okrążeń liczy czas z `itow_ms` próbki (czas tygodnia GPS, krok 40 ms
  przy 25 Hz). Symulator musi dawać monotoniczny `itow_ms` o stałym kroku
  1000/Hz_gps ms, z zawinięciem co tydzień, inaczej delta i interpolacja
  przecięć się rozjadą.

## Kształt docelowy

### Profil auta

`cars/symulator.json`:

```json
{
    "name": "Symulator (biurko)",
    "sources": [{"type": "sim"}],
    "limits": { ...kopia limitów corolla_hev.json plus brake_temp_*, tire_pressure_*, oil_pressure z mx5_nc.json... }
}
```

Mój wybór: profil **nie** jest `hidden` (katalog przewidywał ukryty profil
biurkowy), bo kierowca projektu chce wybierać symulację z ekranu Samochód.
Nazwa "(biurko)" i etykieta źródła `SOURCE_LABELS["sim"] = "symulacja
(biurko)"` w `backend/cars/catalog.py` mają chronić przed pomyłką.
`sim` dostarcza i dane auta, i GPS, a `AppStatus` (`backend/app/status.py`)
liczy fix tylko ze źródła o roli "gps" i flagę OBD tylko z roli "car". Mój
wybór: nowa rola `SOURCE_ROLES["sim"] = "both"`, obsłużona w `AppStatus`
(świeże `sim` = i OBD, i GPS z `gps_last`) i w `source_state` w
`backend/screens/cars.py`.

### Pakiet `backend/data_sources/sim/`

| Plik | Co robi | Zależy od |
|---|---|---|
| `service.py` | `SimService(bus, spec, cfg)`: kontrakt źródła (`channels()`, `start()`, `stop()`), wątek generatora, publikacja na szynę, nasłuch `event/timing_reset`, publiczne metody dla API (`settings()`, `apply(...)`, `snapshot()`) | wszystko niżej |
| `driver.py` | wirtualny kierowca: tor jako linia środka w XY, profil prędkości v(s), pozycja s(t), okrążenia, pauza, skok do mety, zjazd do pitu | `backend/tracks/geo.py` |
| `channels.py` | czyste funkcje stan kierowcy → wartości kanałów (§ Generator), stan "wolnych" kanałów (temperatury, paliwo, bateria) z krokiem dt | `backend/channels/definitions.py` |
| `loop.py` | wbudowana pętla bez toru (Jazda): stała geometria ~2,5 km | `backend/tracks/model.py` |
| `overrides.py` | ręcznie/offset/szum per kanał, "nad próg", reset; czyste, testowalne | — |
| `faults.py` | zanik GPS, cisza OBD, burst: stan z czasem końca | — |
| `api.py` | `SimPanelServer`: HTTP + JSON (§ API), serwuje `panel/index.html` i `HELP.md` | `service.py` + obiekty z bootstrapu |
| `panel/index.html` | strona panelu, jeden plik, vanilla JS, odpytuje `/api/state` co 250 ms | `api.py` |
| `HELP.md` | "Jak to działa" po polsku, dla operatora; serwowany na `/api/help` | — |

`backend/cars/sources.py`: `FACTORIES["sim"] = _sim`. Fabryka dostaje tylko
`(bus, spec, cfg)` jak inne źródła.

`backend/app/bootstrap.py`: gdy `sources.services` zawiera `"sim"`, buduje
`SimPanelServer(sim, registry=registry, state_store=state_store,
kafka=kafka_service, overlays=overlay_manager.get_active_overlays,
session=lambda: menu.sessions.active, recorders=(drive_store, raw_recorder),
cfg=cfg)` i startuje go; zatrzymuje przy wyjściu razem ze źródłami. Alarmy i
ostrzeżenia z `OverlayManager.get_active_overlays()` (typy `CRITICAL_ALARM`
i `WARNING`, własny lock, bez Qt), nie z `AlertsViewModel.activeWarnings`
(property QObject, same alarmy, nie wolno czytać z wątku HTTP). Serwer HTTP
jest wpięty w bootstrapie, nie w fabryce źródła, bo potrzebuje rejestru
kanałów (progi), StateStore ("Teraz"), Kafki (liczniki), nakładek (alarmy),
sesji (tryb) i rekorderów (liczniki `dropped`). Źródło samo zna tylko szynę.

`config.py`:

```python
# ── Symulator (cars/symulator.json) ──────────────────────────────────────────
# Panel sterowania symulacją: strona + JSON API na tym porcie, dla laptopa w tej
# samej sieci. Bez uwierzytelniania — narzędzie testowe w sieci lokalnej; serwer
# startuje tylko, gdy działa źródło "sim".
SIM_PANEL_HOST = os.environ.get("SIM_PANEL_HOST", "0.0.0.0")
SIM_PANEL_PORT = int(os.environ.get("SIM_PANEL_PORT", "8765"))
SIM_SCENARIOS_DIR = "sim_scenarios"      # w STATE_DIR; "Zapisz scenariusz"
# Zapis jazd symulatora osobno od auta: drives.db (jazdy i sesje) i CSV
# trafiają tu, nie do obd_logs/. RAW_SAMPLE_LOG z launchera nie dotyczy
# symulatora; pełny log próbek włącza SIM_RAW_SAMPLE_LOG=1.
SIM_DATA_DIR = os.environ.get("SIM_DATA_DIR", "obd_logs/sim")
SIM_RAW_SAMPLE_LOG = os.environ.get("SIM_RAW_SAMPLE_LOG", "0") == "1"
```

Decyzja kierowcy projektu: jazdy i sesje symulatora **osobno** od auta
(`SIM_DATA_DIR`), żeby przy ×100 nie zapisywać dziesiątek tysięcy wierszy na
sekundę na kartę SD obok prawdziwych jazd. Bootstrap, gdy w profilu jest
źródło `sim`, podaje `DriveStore`, `SqliteSessionRepository` (ta sama baza
`drives.db`, więc ekran Sesje pokazuje wtedy tylko sesje symulatora) i
`RawSampleRecorder` ścieżki pod `SIM_DATA_DIR`, a raw log włącza tylko z
`SIM_RAW_SAMPLE_LOG`.

### Generator

Jedno źródło prawdy: **pozycja auta `s` (metry od mety) na linii środka toru**
i jego prędkość `v`. Wszystko inne wynika z tego.

**Tor.** W Wyścigu: tor wybrany na starcie. Symulator poznaje go z
`event/timing_reset {track: name, sectors: n}` (publikuje go `BusTimingSink`
przy uzbrojeniu) i wczytuje `Track` z `SqliteTrackRepository`: `list()`,
dopasowanie po nazwie (unikalna bez rozróżniania wielkości liter), `get(id)`.
Ścieżka `TRACK_PROFILES_DB` z `cfg` jest względem korzenia repo, a fabryka
źródła nie zna korzenia: bootstrap dokłada `cfg["ROOT"] = root` przed
`start_sources` (Mój wybór). Mój wybór: szyna + repozytorium zamiast nowego
portu do źródła, bo fabryki źródeł dostają tylko `(bus, spec, cfg)`. Tor bez linii środka (migrowany):
symulator buduje pętlę przez środki bramek (łuk między kolejnymi bramkami),
żeby auto przecinało bramki w kolejności. Po `timing_reset {track: None}`
(koniec wyścigu) auto jedzie dalej po ostatnim torze; wbudowana pętla
(`loop.py`) tylko wtedy, gdy od startu procesu nie wybrano żadnego toru.
Pętla leży w stałym miejscu (Mój wybór: okolice Toru Kielce, stała w kodzie),
żeby mapa i GPS miały co pokazać w Jeździe.

**Profil prędkości.** Linia środka → `LocalProjection` → punkty XY →
`cumulative_lengths`. Krzywizna κ(s) z `direction_at` na odcinku ±5 m. Profil
quasi-statyczny: `v_target(s) = min(v_max, sqrt(a_lat_max / κ(s)))`, potem
przebieg w przód ograniczony `a_acc` i w tył ograniczony `a_dec` (klasyczny
"lap sim"). Stałe (Mój wybór, Corolla hybryda na torze): `v_max` 190 km/h,
`a_lat_max` 8 m/s², `a_acc` 3 m/s², `a_dec` 8 m/s². Z tego wychodzi czas
okrążenia `T0`. Panel zadaje `T_set` ± `rozrzut`: na starcie każdego
okrążenia losujemy `T = T_set + N(0, rozrzut)` i skalujemy cały profil przez
`T0/T` (ograniczony do v_max). Lap time w panelu jest więc tym, co pokaże
pomiar okrążeń, z dokładnością do szumu GPS.

**Krok symulacji.** Wątek generatora tyka z `dt` = 1/Hz_wewnętrzne, gdzie
Hz_wewnętrzne = max(100, Hz_czujników, Hz_gps) (Mój wybór). Co tick: `s += v·dt`
(z zawinięciem na długości toru i zliczeniem okrążenia), `v` dąży do
`v_target(s)` z ograniczeniem `a_acc`/`a_dec`, stan wolnych kanałów robi krok
`dt`. Publikacja: co `1/Hz_czujników` wszystkie kanały czujników, co
`1/Hz_gps` paczka GPS (`sensor/gps_*`, `event/gps_fix`, `event/gps_sample`).
Przy Hz wyższym niż tick wewnętrzny publikujemy ten sam stan wielokrotnie:
tak właśnie ma działać test obciążenia (ta sama jazda, gęstsze próbki).

**Kanały z kierowcy** (czyste funkcje w `channels.py`; stałe to Mój wybór,
builder może je dostroić, byle zegary wyglądały jak jazda):

| Kanał | Z czego |
|---|---|
| `speed` | `v` w km/h |
| `wheel_speed_fl/fr/rl/rr` | `speed` ± 0,5 % poślizgu; w zakręcie koła zewnętrzne +, wewnętrzne − (`v·κ·rozstaw/2`) |
| `accel_long` | dv/dt (m/s²) |
| `accel_lat` | v²·κ, znak wg kierunku zakrętu |
| `steering_angle` | κ · rozstaw osi 2,7 m · przełożenie 14, w stopniach, znak jak `accel_lat` |
| `accel_pedal`, `throttle`, `engine_load` | 0–100 % z `accel_long / a_acc` gdy przyspiesza, inaczej 0 (throttle = 0,9·pedał) |
| `brake_pressure`, `brake_pressure_raw`, `brake_pressure_raw_b`, `brake_switch` | z `−accel_long / a_dec`: bar 0–150, raw 0–100, switch 1/0 |
| `rpm` | eCVT: przyspieszając `1100 + 25·speed`, inaczej `max(0, 900 + 10·speed)`; 0 poniżej 20 km/h bez gazu (jazda elektryczna); clamp 0–6500 |
| `clutch_switch` | 0 |
| `gps_latitude/longitude` | `to_latlon(point_at(s))` |
| `gps_heading` | z `direction_at(s)` |
| `gps_speed` | `speed` |
| `gps_altitude` | 300 m |
| `gps_sats`, `gps_hdop`, `gps_fix_quality` | 14, 0,9, 3 (przy zaniku GPS: 3, 9,9, 0) |

**Kanały wolne** (stan z krokiem `dt`, pierwszy rząd ku wartości docelowej:
`x += (cel − x)·dt/τ`):

| Kanał | Cel | τ | Start |
|---|---|---|---|
| `coolant_temp` | 88 + 12·obciążenie (0–1 z pedału) | 120 s | ambient |
| `oil_temp` | 95 + 20·obciążenie | 300 s | ambient |
| `intake_temp` | ambient + 12 + 10·obciążenie | 60 s | ambient |
| `brake_temp_*` | 60 + 400·hamowanie (0–1) | 15 s grzanie / 60 s chłodzenie | ambient |
| `gearbox_temperature`, `diff_temperature` | 70, 80 | 400 s | ambient |
| `bay_temperature`, `trunk_temperature`, `cabin_temperature` | coolant − 25, ambient + 5, 23 | 200 s | ambient |
| `hv_battery_soc` | brak celu: −0,02 %/s·gaz, +0,05 %/s·hamowanie, clamp 40–80 | — | 60 |
| `fuel_litres`, `fuel_level` | brak celu: −12 l/100 km z przejechanych metrów; level = litry/45·100 | — | 40 l |
| `tire_pressure_*` | 2,3 + 0,2·(brake_temp−ambient)/400 bar | 60 s | 2,2 |

`ambient_temp` = 22 °C. Kanały bez fizyki (`steering_torque_raw`,
`fuel_trim_short/long`, `lambda`, `lambda_target`, `o2_current`, `afr`,
`ignition_timing`, `air_flow`, `baro_pressure`, `oil_pressure`,
`battery_voltage`, `*_humidity`): powolny spacer losowy wokół typowej wartości
(Mój wybór: lambda 1,00, afr 14,7, baro 1013, battery_voltage 14,1,
oil_pressure 1,5 + rpm/2000, ignition 10 + 20·obciążenie, air_flow
∝ rpm·obciążenie, trimy 0, wilgotności 40), zawsze w zakresie `min..max` z
`definitions.py`.

**Co idzie na szynę** dla kanału `k`:

```
wysłane(k) = (ręczne(k) jeśli źródło=ręcznie, inaczej generator(k)) + offset(k) + U(−szum(k), +szum(k))
```

Offset jest stały (nie kumuluje się). Szum to losowa liczba z przedziału
±szum, nowa na każdą próbkę. Oba działają w obu trybach. Wartość ręczna
zastępuje generator dla tego kanału; dla kanałów pochodnych (prędkości kół
od `speed`) ręczne `speed` **nie** zmienia jazdy (pozycja GPS dalej z
kierowcy); Mój wybór, bo inaczej "ręcznie" miałoby ukryte skutki. Zapisano
to w HELP.md.

**Awarie.** `zanik GPS N s`: przez N s nie idą `sensor/gps_latitude/longitude/
speed/heading/altitude`, `gps_fix_quality`=0, `event/gps_fix {fix: False}`,
`event/gps_sample` z `fix: 0` (tak jak RaceBox bez fixa: `GpsFeed` dalej
dostaje próbki). Pomiar okrążeń (`gate_timer.py`) uznaje okrążenie za
niepewne tylko wtedy, gdy dziura dłuższa niż 1 s przypada na przejazd przez
metę; dziura gdzie indziej daje co najwyżej pominiętą bramkę sektora
(`valid: False`). Dlatego awaria ma pole wyboru "na przejeździe przez metę"
(Mój wybór): zaznaczone = zanik zaczyna się N/2 s przed następnym
przecięciem mety (symulator zna `s` i `v`), żeby jednym kliknięciem dostać
okrążenie niepewne. `cisza OBD N s`: żadnych `sensor/*` poza GPS,
`event/obd_status {connected: False, via: "sim"}` na początku i
`{connected: True}` na końcu; w dzisiejszej aplikacji nikt tego zdarzenia nie
konsumuje (drive store tylko z `trigger_topic`), więc ciszę widać przez
świeżość: menu po 5 s, zegary "—" po 30 s. `burst N`: jednorazowo N próbek
wszystkich kanałów w pętli bez czekania (ten sam stan, kolejne stemple
czasu), na wątku generatora, żeby nie mieszać kolejności.

**Zdarzenia stanu.** Symulator subskrybuje `event/timing_reset`,
`event/lap_completed`, `event/lap_started`, żeby pasek stanu panelu pokazał
tor, numer okrążenia i ostatni czas bez pytania dashu. Jazda/Wyścig/menu
rozróżnia `SimPanelServer`, nie źródło: dostaje z bootstrapu
`menu.sessions.active` (`SessionInfo.kind`, `backend/sessions/manager.py`).

### Panel

Jedna strona, dwie zakładki: **Sterowanie** i **Jak to działa**.

Pasek u góry: nazwa, status połączenia z API (zielony/czerwony, adres),
tryb i tor z numerem okrążenia i ostatnim czasem, "szyna N wart./s"
(liczone przez symulator: ile opublikował w ostatniej sekundzie), liczniki
Kafki (`link_state()`: paczki, odczyty, pominięte, odrzucone, błędy
dostarczenia, healthy; "Kafka: wyłączona" gdy `KAFKA_ENABLED=0`), aktywny
alarm/ostrzeżenie (klucz + wartość), i "zapis: drive store wł./wył.
(odrzucone N), raw log wł./wył. (odrzucone N)".

Lewa kolumna:

- **Tempo generowania.** Dwa pola liczbowe w Hz: czujniki (każdy kanał) i
  GPS. Klocki ×1, ×10, ×50, ×100, ×500 przy czujnikach (×1 = 6 Hz), ×1, ×2,
  ×4, ×10 przy GPS (×1 = 25 Hz); klocek wpisuje liczbę do pola, pole da się
  nadpisać ręcznie. Zakres 1–2000 Hz (Mój wybór; powyżej jeden wątek
  Pythona i tak nie nadąży, a panel pokaże realne "wart./s"). Pole "kanały
  włączone N/N" (ile kanałów publikujemy; wyłączone = nie publikujemy wcale,
  zegar pokazuje "—"). Pod spodem wyliczona suma wartości/s.
- **Jazda po torze.** Szkic toru (SVG z linii środka, kropka auta, meta),
  czas okrążenia (m:ss.s), rozrzut (s), przyciski Pauza/Wznów, Skok do mety
  (ustawia `s` na 20 m przed metą, z aktualną prędkością), Wjazd do pitu
  (Mój wybór: zatrzymanie na 20 s tuż za metą: v→0, pedał 0, potem start).
  W Jeździe pokazuje "pętla wbudowana".
- **Awarie.** Trzy wiersze z polem czasu/liczby i przyciskiem Start/Wyślij;
  trwająca awaria pokazuje odliczanie. Opis jednym zdaniem pod każdą.
- **Wszystko na generator** (reset ręcznych, offsetów, szumów, awarii; nie
  rusza Hz i toru) i **Zapisz scenariusz** / **Wczytaj scenariusz**:
  JSON ze wszystkimi ustawieniami panelu (Hz, czas okrążenia, rozrzut,
  nadpisania per kanał) do `STATE_DIR/sim_scenarios/<nazwa>.json`.

Prawa kolumna, **tabela kanałów**, dwie grupy kolumn:

- Podgląd (tylko odczyt): kanał (klucz, jednostka, znacznik ALARM/OSTRZ.
  gdy aktywny), **Teraz** (ostatnia wartość ze StateStore), progi
  ostrz./alarm/max z rejestru.
- Sterowanie: przełącznik generator/ręcznie, pole wartości ręcznej (szare,
  nieaktywne przy "generator"), offset, szum ±, przyciski "ostrz." / "alarm" /
  "max" (tylko gdy kanał ma taki próg; ustawiają ręcznie = próg + 1 % zakresu
  w stronę `direction`) i "norma" (wraca na generator, zeruje offset i szum
  tego kanału).

Kanały w kolejności i grupach z `definitions.py` (nagłówki grup), wszystkie
60, bez zwijania (Mój wybór: 60 wierszy mieści się z przewijaniem; zwijanie
to później, jeśli przeszkadza).

Wygląd: zwykły, czytelny, jasny; bez frameworka. Odpytywanie `/api/state`
co 250 ms; pola wysyłają zmianę przy `change`, nie przy każdym klawiszu.
Gdy API nie odpowiada 2 s: pasek czerwony "brak połączenia", ostatni stan
zostaje wyszarzony.

Zakładka **Jak to działa**: treść `HELP.md` renderowana prosto (nagłówki,
akapity, listy, tabele; mały renderer w JS albo serwer oddaje gotowy HTML z
Markdownu; Mój wybór: serwer oddaje `text/markdown`, strona ma ~40 linii
renderera). HELP.md opisuje: wirtualnego kierowcę i co z czego wynika,
generator/ręcznie/offset/szum ze wzorem i przykładem (oil_temp 96,2 + 5 ±
0,5), co robi Hz, awarie, scenariusze, zasadę "ręczne speed nie zmienia
jazdy". Ten plik jest jedynym miejscem tego opisu; architektura
(`docs/architektura-pokladowa.md`) dostaje jeden akapit z odnośnikiem.

### API

Wszystko JSON, `Content-Type: application/json`, nagłówek
`Access-Control-Allow-Origin: *` (strona hostowana gdzie indziej ma działać),
`OPTIONS` obsłużone. Błędy: 400 z `{"error": "..."}` po polsku.

| Metoda i ścieżka | Co |
|---|---|
| `GET /` | `panel/index.html` |
| `GET /api/help` | `HELP.md` jako `text/markdown` |
| `GET /api/state` | cały stan do odrysowania (niżej) |
| `PUT /api/rate` | `{"sensor_hz": 6, "gps_hz": 25}` (jedno lub oba) |
| `PUT /api/drive` | `{"lap_time_s": 102.0, "spread_s": 1.5, "paused": false}` (dowolny podzbiór) |
| `POST /api/drive/jump_to_finish`, `POST /api/drive/pit` | akcje |
| `PUT /api/channels/<key>` | `{"source": "generator"\|"manual", "manual": 114.0, "offset": 0, "noise": 0, "enabled": true}` (podzbiór) |
| `POST /api/channels/<key>/cross` | `{"level": "warning"\|"alarm"\|"max"}` |
| `POST /api/channels/<key>/normal` | generator, offset 0, szum 0 |
| `POST /api/reset` | wszystko na generator |
| `POST /api/faults/gps_loss` | `{"seconds": 10}` |
| `POST /api/faults/obd_silence` | `{"seconds": 30}` |
| `POST /api/faults/burst` | `{"samples": 2000}` |
| `GET /api/scenarios`, `PUT /api/scenarios/<name>`, `POST /api/scenarios/<name>/load` | lista, zapis, wczytanie |

`GET /api/state`:

```json
{
  "sim": {"sensor_hz": 6, "gps_hz": 25, "bus_rate": 560, "channels_enabled": 60, "channels_total": 60},
  "drive": {"track": {"name": "Tor Kielce", "id": "tor-kielce", "builtin": false, "length_m": 4100,
                      "centerline": [[lat, lon], ...], "finish": [[lat, lon], [lat, lon]]},
            "s_m": 1234.5, "lap": 3, "last_lap_s": 102.31, "lap_time_s": 102.0, "spread_s": 1.5,
            "paused": false, "pit": false},
  "mode": {"kind": "race"|"drive"|null, "sectors": 4},
  "faults": {"gps_loss_until": 0.0, "gps_loss_at_finish": false, "obd_silence_until": 0.0},
  "kafka": {"enabled": true, "running": true, "healthy": true, "batches": 4120, "readings": 41203,
            "skipped": 0, "dropped": 0, "delivery_errors": 0},
  "recording": {"dir": "obd_logs/sim", "drive_store": {"enabled": true, "dropped": 0}, "raw_log": {"enabled": false, "dropped": 0}},
  "alarms": [{"key": "coolant_temp", "level": "alarm", "value": 114.0, "name": "Coolant Temp"}],
  "channels": [{"key": "coolant_temp", "label": "Coolant Temp", "unit": "°C", "group": "Temperatury",
                "now": 114.0, "stale": false, "thresholds": {"warning": 105, "alarm": 113, "max": null, "direction": "high"},
                "source": "manual", "manual": 114.0, "offset": 0.0, "noise": 0.0, "enabled": true}, ...],
  "server_time": 1761130000.0
}
```

Pola Kafki: wprost z `KafkaTelemetryService.link_state()` (klucze `batches`,
`readings`, `skipped`, `dropped`, `delivery_errors`, `running`, `healthy`;
kolejki tam nie ma). `channels[].now` i `stale` ze StateStore
(`get_sensor_values`, `get_sensor_timestamps`, `sensor_stale_after`).
`alarms` z `OverlayManager.get_active_overlays()`: nakładki typu
`CRITICAL_ALARM` → `level: "alarm"`, `WARNING` → `level: "warning"`, z pól
`sensor_key`, `value`, `name` (builder sprawdza kształt wpisu).
`recording.*.dropped` z liczników obu rekorderów.

Mode `kind`: z `menu.sessions.active` (`SessionInfo.kind`: "drive" / "race",
`None` w menu). `event/display_state` nie niesie trybu (stała "console").

### Wątki i czas

- Generator: jeden wątek `SimThread` (daemon), jak `ToyotaPollService`.
  Publikacje na szynę z tego wątku; subskrybenci (StateStore, Kafka, drive
  store) działają na nim, jak dziś na wątku OBD.
- API: `ThreadingHTTPServer` na własnym wątku; zmiany ustawień wchodzą do
  `SimService` pod jednym `Lock`, generator czyta migawkę ustawień raz na
  tick. Żadnych wywołań Qt z wątku API.
- Czas symulacji dla `itow_ms`: `int((monotonic − start)·1000) % WEEK_MS`,
  wyrównany do kroku `1000/Hz_gps`. Stemple szyny (Kafka) to jak dziś:
  `time_ns` przy publikacji.
- Pauza: `v = 0`, `s` stoi, próbki GPS i czujniki dalej płyną (auto stoi na
  torze). Wartości wolne dalej liczą (silnik stygnie).

### Testy

`tests/sim/`: `test_driver.py` (profil prędkości na kwadracie i na kole:
wolniej w zakrętach, czas okrążenia = zadany ±1 %, skok do mety, pauza,
zawinięcie), `test_channels.py` (spójność: `speed`→koła, κ→kierownica i
`accel_lat`, hamowanie→`brake_*`, temperatury dążą do celu, paliwo maleje),
`test_overrides.py` (wzór wysłane = ręczne/generator + offset + szum, "nad
próg" w obu kierunkach, reset), `test_faults.py` (zanik GPS zmienia
`event/gps_sample.fix` i wstrzymuje `gps_*`, cisza OBD i `obd_status`),
`test_service.py` (kontrakt źródła: `channels()` = wszystkie klucze z
`definitions` poza pięcioma wyjściami pomiaru okrążeń, publikacje przy
zadanym Hz z podstawionym zegarem, reakcja na `event/timing_reset` z
repozytorium w `tmp_path`), `test_api.py`
(`SimPanelServer` na porcie 0, `http.client`: `GET /api/state` ma wszystkie
sekcje, `PUT` zmienia, błędne JSON → 400, CORS), `test_catalog_sim.py`
(profil `symulator` jest w katalogu, nieukryty, etykieta źródła).
Istniejące: `test_car_sources.py` dostaje przypadek `sim`.

Pomiar okrążeń end-to-end: test z `GateLapTimer`, `GpsFeed` i `SimService`
na prostym torze (prostokąt z metą i jedną bramką sektora) z zegarem
sterowanym: po jednym okrążeniu symulatora `event/lap_completed` ma
`certain: True` i `lap_time` ≈ zadany.

## Co zostaje budowniczemu

- Dokładne stałe fizyki i kształt wbudowanej pętli; kryterium: zegary
  wyglądają jak jazda, pomiar okrążeń liczy czysto.
- Układ i styl strony w granicach § Panel; kolejność kolumn.
- Kształt wpisu z `get_active_overlays()` i liczników `dropped` rekorderów.
- Jak renderować `HELP.md` (mini-renderer w JS albo po stronie serwera).
- Zachowanie przy torze bez linii środka (pętla przez bramki) poza tym, że
  bramki mają być przecinane w kolejności.

## Jak to sprawdzić ręcznie (po zbudowaniu)

1. Na Pi: Samochód → "Symulator (biurko)" → restart. W menu status pokazuje
   źródło "symulacja" jako działające, GPS fix.
2. Laptop: `http://<ip-pi>:8765/`. Pasek zielony, tabela żyje.
3. Jazda: zegary ruszają, prędkość faluje jak na torze. ×100: "szyna" rośnie
   stukrotnie, zegary bez zmiany.
4. Wyścig → tor: na panelu szkic toru i kropka; po ~czasie okrążenia pasek
   okrążeń na dashu pokazuje okr. 1 z czasem ≈ zadanemu.
5. `coolant_temp` → "alarm": na dashu alarm; "norma": gaśnie.
6. Zanik GPS 10 s z zaznaczonym "na przejeździe przez metę": okrążenie
   "niepewne" na pasku. Bez zaznaczenia, w środku okrążenia: najwyżej
   pominięty sektor, okrążenie pewne.
7. Na laptopie broker z `chronoracer/core/dev-only/dev-docker`; na Pi
   `KAFKA_ENABLED=1 KAFKA_SECURITY=plaintext KAFKA_BOOTSTRAP=<ip-laptopa>:9092`:
   liczniki Kafki na panelu rosną (paczki, odczyty); po stronie laptopa w
   temacie `data` są paczki `SensorBatch` z kluczami czujników.
8. ×100 przy włączonej Kafce: "szyna" ≈ 56 000 wart./s; liczniki `dropped`
   rekorderów i `delivery_errors` Kafki mówią, gdzie łańcuch pęka.
