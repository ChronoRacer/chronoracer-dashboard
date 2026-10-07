# Menu główne, tryby, tory, sesje — projekt techniczny

Data: 2026-10-07 · gałąź `feature/menu-glowne` (worktree `~/dashboard_app_menu`, od
`refactor/backend-layout` 72fb81c) · źródło wymagań: `docs/koncepcja-menu-glownego.md`
(ustalenia kierowcy z 2026-10-07) · wdrożenie w aucie: **nie** (tylko do przejrzenia).

## Cel

Aplikacja po starcie pokazuje **menu główne**. Nic nie startuje samo: żaden tryb, żaden zapis
sesji, żaden pomiar okrążeń. Z menu:

| zakładka | co robi |
|---|---|
| **Jazda** | tryb: zegary (układy kierowcy) + mapa jako moduł; zapis sesji „jazda” od wejścia do wyjścia |
| **Wyścig** | auto z ustawień (pokazane, nie pytane) → wybór toru → tryb: zegary + pasek okrążeń/sektorów/delty; zapis sesji „wyścig” z okrążeniami |
| **Tory** | lista torów z podglądem mapy; nagraj tor przejazdem; wgraj z pendrive’a; zmień nazwę, ustaw linie, usuń |
| **Samochód** | lista profili `cars/*.json`, wybór auta (zmiana = ponowne uruchomienie aplikacji, tylko z menu) |
| **Sesje** | lista zapisanych jazd i wyścigów + okrążenia i sektory (wersja podstawowa) |
| **Ustawienia** | profil kierowcy, układy zegarów (edycja zegarów jest **tylko tutaj**), progi alarmów, wiadomość do boksu |

Zasady (od kierowcy, bez wyjątków):
- **W trybie (Jazda, Wyścig) jest tylko przełączanie widoków (układów)** — żadnej edycji zegarów,
  torów ani ustawień. Działa też potwierdzanie alarmów (OK/ESC), bo to bezpieczeństwo.
- **Konfiguracja nie jeździ**: w Torach/Ustawieniach nie liczy się okrążeń i nie zapisuje sesji.
- **Ekran nie jest dotykowy** — wszystko z klawiatury; pola tekstowe przyjmują litery z klawiatury.
- **Auto nigdy nie zmienia się w trakcie trybu** — ekran Samochód jest osiągalny tylko z menu głównego.
- **Tylko pętle** (start = meta, jedna bramka), **maks. 5 sektorów** (S1…S5 = do 4 bramek sektorów).
- **SOLID**: wszystko, co może mieć kilka implementacji, ma kontrakt (Protocol/ABC), a moduły
  wyższego poziomu zależą od kontraktów, nie od SQLite/pendrive’a/Qt.

## Architektura w jednym obrazku

```
 klawiatura ──► InputSource ──► akcje ("Up", "OK", "text:a", "config:+1" …)
                                   │ (wątek GUI)
                                   ▼
                       ShellBridge (Qt) ──► Navigator ──► route(akcja) ──► Screen.handle()
                             │  state (QVariantMap)          stos ekranów (Python, bez Qt)
                             ▼                                    │ używa kontraktów:
                    QML: DashWindow                               ▼
                     ├─ DashContent (zegary) ◄── DashPort ── Mode (DriveMode / RaceMode)
                     ├─ ShellView (strony menu)               ├─ SessionManager ─► SessionRecorder[] (DriveStore, RawSampleRecorder)
                     └─ RaceStrip ◄── timing (TimingBridge)   └─ LapTimer (GateLapTimer) ◄── GpsFeed ◄── RaceBox event/gps_sample
                                                           TrackRepository (SQLite) ◄─ TrackSource (USB) / TrackRecorder
```

Ekrany są w Pythonie (stan + obsługa klawiszy, testowalne bez Qt); QML tylko rysuje słownik
`view()` ekranu. Ten sam stan idzie do lustra pit-wallu (`report_ui("shell", …)`).

## Pakiety i odpowiedzialności

```
backend/gps/         próbki GPS (GpsSample) i ich rozsyłanie (GpsFeed) — wspólne dla torów i pomiaru
backend/tracks/      domena torów: model, geometria, format pliku, repozytorium, źródła, nagrywanie
                     (kontrakty w contracts.py: TrackRepository, TrackSource, MediaMounts, TraceRecorder)
backend/timing/      kontrakt pomiaru okrążeń, GateLapTimer, postęp/delta, zdarzenia na szynę
backend/sessions/    sesja (model), kontrakty (contracts.py: SessionRecorder, SessionRepository), SessionManager,
                     SqliteSessionRepository
backend/modes/       Mode (kontrakt), DriveMode, RaceMode
backend/shell/       szkielet UI bez Qt: Screen, Navigator, route(), ekrany ogólne, formatowanie; bridge.py = jedyny plik z Qt
backend/screens/     ekrany aplikacji (menu główne, tory, auta, sesje, ustawienia, tryby)
backend/app/         porty do istniejącego Dashboard, TimingBridge (Qt), restart aplikacji, status
backend/cars/        + catalog.py (lista aut), selection.py (zapamiętany wybór auta)
backend/inputs/      + akcje tekstowe w kontrakcie, klawiatura z literami
car/shell/           QML: ShellView, strony (HomePage, MenuPage, ListPage, …), TrackMap, RaceStrip
```

`backend/` nie importuje `config` (jak dotąd) — wartości podaje `main()`.

---

## 1. Tory (`backend/tracks/`)

### 1.1 Model (`model.py`)

```python
LatLon = tuple[float, float]          # (lat, lon), WGS84, stopnie
MAX_SECTORS = 5                       # S1..S5
MAX_SECTOR_GATES = MAX_SECTORS - 1    # 4 bramki sektorów + bramka start/meta
MIN_GATE_M, MAX_GATE_M = 3.0, 200.0
MAX_NAME_LEN = 40

class TrackError(ValueError): ...

@dataclass(frozen=True)
class Gate:
    a: LatLon          # jadąc do przodu: a po LEWEJ ręce kierowcy
    b: LatLon          #                   b po PRAWEJ
    def length_m(self) -> float
    def midpoint(self) -> LatLon

@dataclass(frozen=True)
class Track:
    id: str                                # slug, unikalny w repozytorium
    name: str
    start_finish: Gate
    sectors: tuple[Gate, ...] = ()         # bramki sektorów w kolejności jazdy, ≤ 4
    centerline: tuple[LatLon, ...] = ()    # zamknięta pętla od start/mety; pusta dla torów ze starej bazy
    length_m: float | None = None
    width_m: float | None = None
    source: str = "recorded"               # "recorded" | "imported" | "migrated"
    created_at: float = 0.0                # czas uniksowy
    notes: str = ""
    def sector_count(self) -> int          # len(sectors) + 1
    def validate(self) -> None             # TrackError z polskim komunikatem dla kierowcy

@dataclass(frozen=True)
class TrackInfo:                           # wiersz listy (bez linii środka)
    id: str; name: str; sector_count: int; length_m: float | None; source: str; created_at: float

def slugify(name: str) -> str              # "Tor Poznań" -> "tor-poznan"; puste -> "tor"
def name_sort_key(name: str) -> str        # sortowanie po polsku bez znaków diakrytycznych (ł→l)
```

`validate()`: nazwa niepusta po `strip()`, ≤ 40 znaków; bramki: `a ≠ b`, długość w
[3, 200] m; ≤ 4 bramki sektorów; współrzędne w zakresie (|lat| ≤ 90, |lon| ≤ 180).

### 1.2 Geometria (`geo.py`) — czyste funkcje

```python
def distance_m(p: LatLon, q: LatLon) -> float                   # haversine
class LocalProjection:                                          # płaski układ wokół punktu (dokładny do kilku km)
    def __init__(self, origin: LatLon)
    def to_xy(self, p: LatLon) -> tuple[float, float]           # (wschód_m, północ_m)
    def to_latlon(self, xy) -> LatLon
def cross(u, v) -> float                                        # u.x*v.y - u.y*v.x
def segment_intersection(p0, p1, q0, q1) -> tuple[float, float] | None   # (t na p, u na q) ∈ [0,1]², None gdy brak/równoległe
def cumulative_lengths(pts) -> list[float]                      # s[0]=0
def polyline_length(pts, closed=False) -> float
def simplify(pts, tolerance_m) -> list[int]                     # Douglas–Peucker, iteracyjnie; zwraca indeksy (zawsze pierwszy i ostatni)
def point_at(pts, cum, s) -> tuple[float, float]                # punkt na długości s (obcięte do [0, L])
def direction_at(pts, cum, s, span_m=5.0) -> tuple[float, float]  # wektor jednostkowy kierunku jazdy w s
def gate_across(center, direction, length_m) -> tuple[xy, xy]   # (a, b): a = lewa strona jazdy, b = prawa
def project(pts, cum, p) -> tuple[float, float]                 # (s najbliższego punktu, odległość)
```

Konwencja kierunku bramki: `cross(b − a, ruch) > 0` ⇔ przejazd do przodu. Sprawdzenie: jazda na
północ, `a` na zachodzie, `b` na wschodzie → `b − a = (+, 0)`, ruch `(0, +)`, iloczyn > 0.

### 1.3 Format pliku (`format.py`)

```python
class TrackFormatError(ValueError): ...
class TrackFormat(Protocol):
    name: str                          # "electra-track v1"
    extensions: tuple[str, ...]        # (".json",)
    def can_decode(self, data: bytes) -> bool
    def decode(self, data: bytes) -> Track         # TrackFormatError z komunikatem po polsku
    def encode(self, track: Track) -> bytes
class ElectraTrackJson:                # implementuje TrackFormat
FORMATS: tuple[TrackFormat, ...] = (ElectraTrackJson(),)
```

Plik (UTF-8, jak w koncepcji; współrzędne `[lat, lon]`, 7 miejsc po przecinku):

```json
{"format": "electra-track", "version": 1, "id": "poznan", "name": "Tor Poznań",
 "startFinish": {"a": [52.417, 16.8105], "b": [52.4172, 16.8109]},
 "sectors": [{"a": [...], "b": [...]}],
 "centerline": [[52.4171, 16.8107], ...],
 "lengthM": 4083, "widthM": 12,
 "source": "recorded", "createdAt": 1791370000.0, "notes": ""}
```

- Wymagane: `format == "electra-track"`, `version` (1; wyższa → błąd „nowsza wersja formatu”),
  `name`, `startFinish`. Reszta opcjonalna (`id` z `slugify(name)`, `sectors` = [],
  `centerline` = []).
- `lengthM` zawsze przeliczane z linii środka, gdy ta jest (wartość z pliku ignorowana).
- Limity: plik ≤ 5 MB, linia środka ≤ 20 000 punktów, ≤ 4 sektory. Po zdekodowaniu `validate()`.
- `encode(decode(x))` zachowuje wszystkie pola (do 7 miejsc po przecinku).

### 1.4 Repozytorium (`repository.py`)

```python
class TrackRepository(Protocol):
    def list(self) -> list[TrackInfo]                       # po nazwie (name_sort_key)
    def get(self, track_id: str) -> Track | None
    def save(self, track: Track) -> Track                   # wstaw lub zastąp po id; zwraca zapisany tor
    def rename(self, track_id: str, name: str) -> Track     # TrackError: brak toru / zła nazwa / nazwa zajęta
    def delete(self, track_id: str) -> bool
    def unique_name(self, base: str, exclude_id: str | None = None) -> str   # "X", "X 2", "X 3"…
    def unique_id(self, base: str) -> str

class SqliteTrackRepository:   # implementuje TrackRepository; plik config.TRACK_PROFILES_DB
```

- Tabela `tracks(id TEXT PRIMARY KEY, name TEXT NOT NULL, name_key TEXT NOT NULL UNIQUE,
  data TEXT NOT NULL, created_at REAL NOT NULL, updated_at REAL NOT NULL)`; `data` = plik
  `ElectraTrackJson` (format wymiany = format zapisu, jedna (de)serializacja); `name_key` =
  `name.strip().casefold()`.
- `save()` toru o nazwie zajętej przez **inny** tor → nazwa dostaje „ 2”, „ 3”… (jak stary
  serwis); nigdy nie nadpisuje innego toru.
- **Migracja starej bazy** (`track_profiles` w tym samym pliku): raz (znacznik w tabeli
  `meta(key, value)`, klucz `legacy_migrated`), dla każdego wiersza ze skonfigurowaną linią
  startu (`start_lat`/`start_lon` ≠ 0): bramka start/meta = `gate_across(punkt, kierunek z
  heading, width)` (heading kompasowy: 0 = N, 90 = E; kierunek = `(sin h, cos h)`), bramki
  sektorów z `sector1_*`, `sector2_*` (tylko skonfigurowane, w tej kolejności), linia środka
  pusta, `source="migrated"`, `created_at = created_ts`. Stara tabela zostaje nietknięta.
- Każde wywołanie otwiera i zamyka połączenie (edycje są rzadkie).

### 1.5 Źródła torów (`sources.py`)

```python
class TrackSource(Protocol):
    label: str                                   # „Pendrive” — w menu
    def available(self) -> list[TrackInfo]       # nigdy nie rzuca (błędy → [] + status)
    def load(self, track_id: str) -> Track        # TrackError / TrackFormatError
    def status(self) -> str                       # "" gdy OK, inaczej powód po polsku

class MediaMounts(Protocol):
    def roots(self) -> list[str]                 # katalogi zamontowanych nośników
class RemovableMedia:                            # /media/<user>/*, /run/media/<user>/* — tylko punkty montowania
class UsbTrackSource:                            # implementuje TrackSource
    def __init__(self, mounts: MediaMounts, formats=FORMATS, folder="tracks", max_files=200)
```

- Szuka katalogu `tracks` bez względu na wielkość liter (`TRACKS`, `Tracks` na FAT).
- `track_id` = ścieżka pliku. `load()` zwraca tor ze `source="imported"`.
- Statusy: „Brak pendrive’a”, „Na pendrivie nie ma katalogu tracks/”, „Brak plików torów w
  tracks/”, „Pominięto N plików, których nie da się odczytać”.
- `ApiTrackSource` (pit-wall/serwer) — później, jako kolejna implementacja `TrackSource`; dziś
  nie powstaje (YAGNI), ale ekran importu przyjmuje dowolne `TrackSource`.

### 1.6 Nagrywanie toru (`recorder.py`)

```python
@dataclass(frozen=True)
class RecordedTrace:
    points: tuple[LatLon, ...]
    times: tuple[float, ...]
    def length_m(self) -> float

class TrackRecorder:                      # słuchacz próbek GPS (GpsFeed); bezpieczny wątkowo
    MIN_STEP_M = 0.5                      # postój nie mnoży punktów
    def start(self) -> None
    def stop(self) -> RecordedTrace
    def on_sample(self, s: GpsSample) -> None    # tylko z fixem i tylko w trakcie nagrywania
    recording: bool; point_count: int; distance_m: float; elapsed_s: float; last_point: LatLon | None
    def snapshot(self, max_points: int = 400) -> list[LatLon]

MIN_TRACE_M = 200.0
def trace_xy(trace) -> tuple[list[xy], LocalProjection]     # rzut śladu (punkt odniesienia = pierwszy punkt)
def loop_xy(trace, start_s) -> list[xy]                     # pętla od start/mety w tym samym rzucie (jak w build_track)
def build_track(trace, start_s, sector_offsets_m, gate_length_m, name, track_id,
                width_m=None, created_at=None) -> Track
```

Edytor bramek pracuje zawsze na `RecordedTrace`: przy nagraniu to ślad z przejazdu, przy „Ustaw
linie od nowa” — linia środka istniejącego toru (czasy dowolne, rosnące); wynik `build_track`
dostaje wtedy z powrotem `id`, `name`, `source`, `created_at` starego toru.

`build_track`: rzut śladu na XY (`LocalProjection(points[0])`), bramka start/meta w `start_s`
prostopadle do kierunku jazdy (`direction_at`), długość `gate_length_m`. Pętla = ślad od
`start_s` do następnego przecięcia bramki start/meta (szukane od `start_s + 50 m`); gdy go nie ma
— ślad od `start_s` do końca + od początku do `start_s` (nagranie = jedno okrążenie). Linia
środka = pętla uproszczona Douglasem–Peuckerem (1 m; gdy > 1500 punktów — większa tolerancja).
`sector_offsets_m` = odległości bramek sektorów **za** start/metą wzdłuż pętli: rosnące, każda
≥ 20 m od poprzedniej i ≤ długość − 20 m, maks. 4. Ślad < 200 m → `TrackError("Za krótki
przejazd …")`.

---

## 2. Pomiar okrążeń (`backend/timing/`)

### 2.1 Próbki GPS (`sample.py`)

RaceBox (`bus_updates`) publikuje dodatkowo, dla każdej ramki, **zawsze** (także bez fixa):

```
event/gps_sample  {"itow_ms": int, "lat": float, "lon": float, "speed_kmh": float,
                   "heading_deg": float, "fix": bool, "sats": int, "hacc_m": float}
```

```python
@dataclass(frozen=True)
class GpsSample:
    t: float                  # sekundy; czas GPS (iTOW) gdy jest, inaczej monotoniczny czas odbioru
    lat: float; lon: float
    fix: bool
    speed_kmh: float = 0.0; heading_deg: float = 0.0; sats: int = 0
    accuracy_m: float | None = None

class GpsSampleAdapter:          # słownik z szyny → GpsSample; rozwija przejście tygodnia GPS w iTOW
    def convert(self, data: dict) -> GpsSample | None
class GpsFeed:                   # subskrybuje event/gps_sample, rozsyła do słuchaczy (kopiowana lista pod blokadą)
    def __init__(self, bus, adapter: GpsSampleAdapter | None = None)
    def start(self) / stop(self)
    def add_listener(self, fn: Callable[[GpsSample], None]) / remove_listener(self, fn)
    last: GpsSample | None
```

Czas iTOW (ms od początku tygodnia GPS) daje dokładne 40 ms między próbkami bez drgań
Bluetooth; spadek iTOW o > pół tygodnia = nowy tydzień (+604 800 000 ms).

### 2.2 Kontrakt (`base.py`)

```python
@dataclass(frozen=True)
class LapResult:
    lap_number: int                        # 1 = pierwsze pełne okrążenie
    lap_time: float
    sectors: tuple[float | None, ...]      # długość = track.sector_count(); None = pominięta bramka
    valid: bool                            # wszystkie bramki sektorów w kolejności i okrążenie pewne
    best_lap_time: Optional[float]         # najlepszy czas w tej sesji (po tym okrążeniu); None: brak pewnego
    started_t: float; ended_t: float
    certain: bool = True                   # oba przejazdy linii start/mety bez wątpliwości

class TimingSink(Protocol):                # dokąd idą wyniki
    def reset(self, track: "Track | None") -> None
    def lap_started(self, lap_number: int, t: float) -> None
    def sector_completed(self, lap_number: int, sector: int, sector_time: float, t: float) -> None  # sector 1-based
    def lap_completed(self, result: LapResult) -> None
    def progress(self, lap_number: int, distance_m: float, fraction: float, delta_s: float | None) -> None   # ≤ 10 Hz

class LapTimer(Protocol):
    def arm(self, track: Track, sink: TimingSink) -> None    # czyści stan; okrążenie 1 startuje na pierwszym przejeździe start/mety
    def disarm(self) -> None
    def on_sample(self, sample: GpsSample) -> None
    armed: bool
```

`TimingSinks(sinks)` — złożenie kilku odbiorców (wywołuje wszystkie, błąd jednego nie zatrzymuje
reszty).

### 2.3 `GateLapTimer` (`gate_timer.py`)

Parametry: `min_lap_s` (config `GPS_MIN_LAP_TIME`), `gate_cooldown_s` (config
`GPS_CROSSING_COOLDOWN`), `max_gap_s = 1.0`. Bezpieczny wątkowo (próbki z wątku RaceBoxa,
arm/disarm z GUI).

Dla każdej próbki z fixem: odcinek `poprzednia → bieżąca` (w XY toru) przecinany z każdą bramką;
liczy się tylko przejazd do przodu (`cross(b − a, ruch) > 0`), czas przejazdu interpolowany:
`czas = t_prev + k·(t_cur − t_prev)`, gdzie `k` = położenie przecięcia na odcinku ruchu
(pierwsza wartość z `segment_intersection(prev, cur, a, b)`). Brak fixa albo przerwa >
`max_gap_s` → brak odcinka (nie łączymy punktów przez dziurę). Kilka bramek w jednym kroku → w
kolejności `k`.

- Start/meta: pierwszy przejazd → `lap_started(1)`. Kolejny po ≥ `min_lap_s` → wynik okrążenia
  i start następnego; krótszy → ignorowany (odbicie).
- **Okrążenie niepewne** (przegląd 2026-10-07): odcinek przez dziurę GPS przecina linię start/mety,
  bramka sektora przejechana drugi raz w tym samym okrążeniu albo okrążenie dłuższe niż 1,5 długości
  toru → `valid=False`, `certain=False` i nigdy najlepsze ani wzorzec delty (`best_lap_time` = None,
  dopóki nie ma pewnego okrążenia). Pominięta bramka sektora sama w sobie nie wyklucza z najlepszego.
  Zapis sesji trzyma `laps.certain`, więc „najlepsze” w Sesjach liczy się tak samo jak na pasku.
- Bramka sektora `i`: liczy się raz na okrążenie, tylko po starcie okrążenia i tylko gdy nie
  przejechano już bramki dalszej; pominięte wcześniejsze bramki → ich sektory `None`.
- `sector_completed` dla sektora kończonego bramką `i` (gdy znany początek), a ostatni sektor
  także przy start/mecie (przed `lap_completed`).
- Najlepszy czas = najmniejszy czas okrążenia sesji (ważność sektorów go nie blokuje).

### 2.4 Postęp i delta (`delta.py`)

`LapProgress(track)` — dla toru z linią środka: pozycja = rzut na linię (szukanie lokalne wokół
ostatniego indeksu, pełne gdy odległość > 30 m), odległość od start/mety w metrach, ułamek
okrążenia; ślad najlepszego okrążenia `[(s, czas)]` → `delta = czas − czas_najlepszego(s)`.
Tor bez linii środka → `distance_m` z sumy kroków, `fraction = 0`, `delta = None`.
`GateLapTimer` używa go wewnętrznie i woła `sink.progress()` najwyżej 10 razy na sekundę.

### 2.5 Zdarzenia na szynie (`bus_sink.py` — `BusTimingSink`)

| zdarzenie | dane |
|---|---|
| `event/timing_reset` | `{"track": name \| None, "sectors": n}` |
| `event/lap_started` | `{"lap_num", "t"}` |
| `event/sector_crossed` | `{"lap_num", "sector" (1-based), "sector_time"}` |
| `event/lap_completed` | `{"lap_num", "lap_time", "sectors": [...], "s1", "s2", "s3", "valid", "certain", "best_lap_time"}` (`s1..s3` = pierwsze trzy, zgodność wstecz; `certain` false = okrążenie niepewne, nigdy najlepsze) |
| `sensor/gps_lap_distance`, `sensor/gps_track_progress`, `sensor/gps_delta_best` | liczby (delta tylko gdy znana) |

Stare `backend/race/lap_timing_service.py` i `track_profile_service.py` są **usuwane** — dwa
pomiary okrążeń naraz to błąd.

---

## 3. Sesje (`backend/sessions/`)

```python
@dataclass(frozen=True)
class SessionInfo:
    kind: str                       # "drive" | "race"
    car: str                        # id profilu auta
    track_id: str | None = None
    track_name: str | None = None

@dataclass(frozen=True)
class LapRecord:
    lap_number: int; lap_time: float; sectors: tuple[float | None, ...]; valid: bool; ended_at: float

@dataclass(frozen=True)
class SessionSummary:
    id: int; kind: str; car: str; track_name: str | None
    started_at: float; ended_at: float | None
    lap_count: int; best_lap: float | None
    @property
    def duration_s(self) -> float | None

class SessionRecorder(Protocol):    # kto zapisuje dane sesji
    def begin(self, info: SessionInfo) -> None
    def end(self) -> None

class SessionManager:               # jedno miejsce startu/końca sesji
    def __init__(self, recorders: Sequence[SessionRecorder], clock=time.time)
    def begin(self, info) -> None   # aktywna sesja → najpierw end(); błąd jednego zapisu nie blokuje innych
    def end(self) -> SessionInfo | None
    active: SessionInfo | None; started_at: float | None

class SessionRepository(Protocol):
    def list(self, limit: int = 200) -> list[SessionSummary]    # najnowsze pierwsze
    def laps(self, session_id: int) -> list[LapRecord]
class SqliteSessionRepository:      # czyta obd_logs/drives.db; brak pliku → []; stary schemat → kind "drive", 0 okrążeń
```

**`DriveStore`** (`backend/recording/drive_store.py`) implementuje `SessionRecorder`:
- `trigger_topic=None` → **tylko** sesje jawne (`begin`/`end`); w `main()` tak właśnie. Z
  `trigger_topic` zachowuje dzisiejsze automatyczne jazdy (testy, zgodność).
- Schemat: `drives` + kolumny `kind TEXT`, `track_id TEXT`, `track_name TEXT` (dodawane
  `ALTER TABLE`, gdy brak); nowa tabela `laps(drive_id, lap_num, lap_time, sectors TEXT (JSON),
  valid INTEGER, ended_at REAL)`. Okrążenia nie kopiują próbek — czasy wskazują zakres w `samples`.
- `begin`/`end` i `event/lap_completed` idą przez tę samą kolejkę co próbki (kolejność zachowana).

**`RawSampleRecorder`** implementuje `SessionRecorder`: `begin` otwiera nowy plik
`obd_logs/sesja_<RRRR-MM-DD_GGMMSS>_<kind>.csv`, `end` zamyka; poza sesją nic nie pisze. Nadal
włączany przez `RAW_SAMPLE_LOG`.

---

## 4. Tryby (`backend/modes/`)

```python
@dataclass(frozen=True)
class ModeResult:
    kind: str; duration_s: float; laps: int = 0; best_lap: float | None = None

class Mode(ABC):
    kind: str                     # "drive" | "race"
    title: str                    # "Jazda" | "Wyścig · Tor Poznań"
    def begin(self) -> None       # idempotentne
    def end(self) -> None         # idempotentne
    def result(self) -> ModeResult   # dane do podsumowania; tekst toastu składa ekran
    running: bool; started_at: float | None

class DriveMode(Mode):  __init__(self, sessions: Sessions, car_id: str, clock=time.time)
class RaceMode(Mode):   __init__(self, sessions, car_id, track: Track, timer: LapTimer,
                                 feed: SampleFeed, sink: TimingSink, clock=time.time)
```

`Sessions` (begin/end) i `SampleFeed` (add_listener/remove_listener) to małe Protocol-e w
`backend/modes/` — spełniają je `SessionManager` i `GpsFeed`. Toast po wyjściu (ekran):
„Zapisano jazdę · 23:41” / „Zapisano wyścig · 23:41 · 12 okrążeń · najlepsze 1:42.31”.

`RaceMode.begin`: sesja „race” z torem → `timer.arm(track, TimingSinks([sink, liczniki trybu]))`
→ `feed.add_listener(timer.on_sample)`. `end`: odwrotnie (`remove_listener`, `disarm`, koniec
sesji).

---

## 5. Szkielet UI (`backend/shell/`)

### 5.1 Ekran i nawigator

```python
class Nav(Protocol):                  # co ekran może zrobić z nawigacją
    def push(self, screen: "Screen") -> None
    def pop(self) -> None
    def replace(self, screen: "Screen") -> None
    def pop_to_root(self) -> None
    def remove(self, screen: "Screen") -> None
    def toast(self, text: str, level: str = "info") -> None   # komunikat na 2,5 s

class Screen(ABC):
    kind: ClassVar[str]               # która strona QML rysuje ekran
    overlay: ClassVar[bool] = False   # rysowany NAD ekranem pod spodem (dialogi)
    accepts_text: ClassVar[bool] = False
    nav: Nav | None                   # ustawia Navigator przy push
    title: str
    @abstractmethod
    def view(self) -> dict            # tylko str/int/float/bool/None/list/dict
    def handle(self, action: str) -> bool   # True = obsłużone
    def hint(self) -> str             # pasek klawiszy, np. "↑↓ wybierz · OK otwórz · ESC wróć"
    def on_enter(self) -> None        # pierwszy raz na wierzchu
    def on_resume(self) -> None       # znowu na wierzchu po zdjęciu ekranu nad nim
    def on_leave(self) -> None        # zdjęty ze stosu (ostatecznie)
    def tick(self, now: float) -> None  # 4×/s gdy na wierzchu (ekrany „na żywo”)

class Navigator:                       # implementuje Nav
    def __init__(self, root: Screen, clock=time.monotonic)
    def handle(self, action: str) -> None        # route() + top.handle(); potem powiadomienie, gdy stan się zmienił
    def tick(self, now: float | None = None) -> None
    def snapshot(self) -> dict                    # patrz 5.3
    def add_listener(self, fn: Callable[[dict], None]) -> None
    def close(self) -> None                       # zamknięcie aplikacji: on_leave() wszystkich od góry (kończy tryb i sesję)
```

Powiadomienie słuchaczy tylko wtedy, gdy `snapshot()` różni się od poprzedniego (ekran nie
musi nic zgłaszać sam).

### 5.2 Trasowanie akcji (`router.py`)

```python
def route(action: str, accepts_text: bool) -> str | None
```

| akcja | ekran z polem tekstowym | każdy inny ekran |
|---|---|---|
| `text:<znak>`, `text:space` | do ekranu | ignorowana (litery w czasie jazdy nic nie robią) |
| `text:backspace` | do ekranu | `Cancel` |
| `text:1` … `text:8` | do ekranu | `config:0` … `config:7` (układ o numerze; użyteczne tylko w trybie) |
| pozostałe | bez zmian | bez zmian |

### 5.3 Stan dla QML (`Navigator.snapshot()`)

```
{"base": {...widok...}, "overlay": {...} | null, "toast": {"text", "level"} | null,
 "depth": int, "crumbs": ["Menu", "Tory", "Nowy tor"]}
```

`base` = najwyższy ekran bez `overlay`, `overlay` = ekran na wierzchu, jeśli jest dialogiem.
Każdy widok ma `kind`, `title`, `hint` + pola swojego rodzaju (5.5). Wszystkie teksty już
sformatowane po polsku (`fmt.py`: czasy okrążeń `1:42.31`, poniżej minuty `42.31`, brak `—`;
czas trwania `23:41` / `1:02:05`; odległość `850 m` / `4,08 km`; data `07.10 14:05`).

### 5.4 Ekrany ogólne (`widgets.py`)

| klasa | kind | klawisze |
|---|---|---|
| `MenuScreen(title, items: list[MenuItem], on_cancel=None)` | `menu` | ↑↓ (zawija), OK wybór (tylko `enabled`), ESC wstecz |
| `ListScreen` (abstrakcyjna: `columns()`, `rows()`, `on_ok(row)`, opcj. `detail(row)`, `preview(row)`, `empty_text()`) | `list` | ↑↓, OK, ESC; `refresh()` przy `on_resume` |
| `TextEntryScreen(title, prompt, initial, max_length, apply: Callable[[str], str \| None], after=None)` | `text` (`accepts_text`) | litery/cyfry/spacja dopisują, Backspace i ← usuwają, ↑↓ zmieniają znak „wybieraka”, → dopisuje znak wybieraka (sama klawiatura numeryczna też wystarczy), OK zatwierdza, ESC anuluje |
| `ConfirmDialog(title, message, on_yes, yes="Tak", no="Nie")` | `confirm` (overlay) | ←→↑↓ przełącza (domyślnie „Nie”), OK wybiera, ESC = „Nie” |
| `InfoDialog(title, message, level)` | `message` (overlay) | OK/ESC zamyka |
| `ValueEditScreen(title, fields: list[ValueField], on_save)` | `value_edit` | ↑↓ pole, ←→ −/+ krok (poniżej min = „brak” gdy dozwolone), OK zapis, ESC bez zapisu |

`TextEntryScreen`: `apply(text)` zwraca komunikat błędu (zostajemy na ekranie) albo `None`
(sukces → ekran zdejmuje się sam, potem `after(text)` — tu wolno nawigować i pokazać toast).
Tekst przycięty (`strip`), pusty → błąd „Nazwa nie może być pusta”. Wybierak:
`ABCDEFGHIJKLMNOPQRSTUVWXYZĄĆĘŁŃÓŚŹŻ0123456789 -_.`

### 5.5 Widoki (pola dla QML)

| kind | pola (poza `kind`, `title`, `hint`) |
|---|---|
| `home` | `items: [{id, label, detail, enabled}]` (id: drive, race, tracks, car, sessions, settings), `index`, `status: {car, gpsFix, gpsSats, obd, alarm}` |
| `menu` | `items: [{label, detail, enabled}]`, `index` |
| `list` | `columns: [{key, label, width (ułamek), align}]`, `rows: [{cells: {key: tekst}, tag}]` (tag: "", "active", "best", "action", "dim"), `index` (-1 gdy pusto), `empty`, `detail: {title, lines: [{label, value}]} \| null`, `preview: Map \| null` |
| `text` | `prompt`, `text`, `picker`, `maxLength`, `error` |
| `confirm` | `message`, `options: ["Tak", "Nie"]`, `index` |
| `message` | `message`, `level` ("info" \| "error") |
| `value_edit` | `fields: [{label, value, unit}]`, `index` |
| `mode` | `mode` ("drive" \| "race"), `car`, `startedAt` (czas uniksowy), `track: {name, sectors} \| null` |
| `layout_editor` | `layout` (nazwa), `level` ("rest" \| "section" \| "module") |
| `track_detail` | `map: Map`, `info: [{label, value}]`, `actions: [{label, enabled}]`, `index` |
| `track_record` | `state` ("ready" \| "recording"), `gpsFix`, `gpsSats`, `points`, `distance`, `elapsed`, `map: Map` |
| `gate_editor` | `step` (np. „Linia start/meta”, „Bramka sektora 2”), `map: Map`, `position` („1250 m z 4083 m”), `stepSize` („25 m”), `gates` (liczba ustawionych) |

`Map` (rysuje `TrackMap.qml` na Canvasie, północ w górę, dopasowanie do ramki z marginesem,
bez kafelków — działa bez internetu): `{"line": [[x, y], …], "closed": bool, "gates": [{"a":
[x, y], "b": [x, y], "label": "S/M" | "1" | "2" …, "role": "start" | "sector"}], "marker":
{"a", "b", "label"} | null, "car": [x, y] | null}` — metry na wschód/północ od punktu
odniesienia toru; rzutowanie robi Python.

### 5.6 Most do Qt (`bridge.py`, kontekst QML `shell`)

```python
class ShellBridge(QObject):
    stateChanged = Signal()
    state: QVariantMap  (notify stateChanged)     # Navigator.snapshot()
    @Slot(str) input(action)                      # akcja z QML (testy, rozwój)
    def input_action(self, action: str)           # z wejść (już w wątku GUI)
    # QTimer 4 Hz → navigator.tick(); mirror(name, view) → dashboard.report_ui("shell", snapshot)
```

---

## 6. Ekrany aplikacji (`backend/screens/`)

Każdy ekran dostaje zależności w konstruktorze (wąskie kontrakty, nie „worek usług”). Fabryka
`AppScreens` (`backend/screens/factory.py`) trzyma zależności i tworzy ekrany — `main()` buduje
ją raz.

### 6.1 Menu główne (`HomeScreen`, `home`)
Sześć kafli: Jazda, Wyścig, Tory, Samochód, Sesje, Ustawienia (←→ i ↑↓ przesuwają, OK
otwiera). ESC/+ nic nie robią (to korzeń). Status (`StatusProvider.status() -> dict`): nazwa
auta, `sources` (każde źródło osobno: któryś jego kanał zmienił się < 5 s temu), GPS fix/satelity
(tylko gdy źródło GPS dostarcza dane), OBD (któreś ze źródeł danych auta dostarcza), alarm (tekst
aktywnego alarmu albo "").

### 6.2 Tryby (`ModeScreen`, `mode`)
`on_enter`: `dash.set_editable(False)`, `mode.begin()`. Klawisze:
- ↑ ↓, `config:*` → `dash.send(akcja)` (przełączanie układów — jedyne, co wolno);
- OK → gdy `dash.ack_pending()`: `dash.send("OK")` (potwierdzenie alarmu/flagi), inaczej nic;
- ESC → gdy `ack_pending()`: `dash.send("Cancel")`, inaczej dialog „Zakończyć jazdę?” /
  „Zakończyć wyścig?” (domyślnie „Nie”);
- \+ (Menu) → ten sam dialog; ← → nic.

„Tak” → `mode.end()`, powrót do menu głównego, toast `mode.summary()` (poziom "ok").
`on_leave` (np. zamknięcie aplikacji) → `mode.end()` (idempotentne).

**Jazda**: OK na kaflu → od razu `DriveMode` + `ModeScreen`. **Wyścig**: `RaceTrackPickScreen`
(lista torów z podglądem mapy; tytuł „Wyścig”, auto w panelu obok; pusto → „Brak torów.
Dodaj tor w zakładce Tory.”) → OK → `replace` na `ModeScreen(RaceMode(tor))` (wyjście wraca od razu do menu).

### 6.3 Tory
- `TrackListScreen` (`list`): na górze wiersze-akcje „+ Nagraj nowy tor” i „+ Wgraj (<źródło>)”
  — po jednym na `TrackSource`, dziś „+ Wgraj (pendrive)” (tag `action`), potem tory: Nazwa,
  Długość, Sektory, Źródło (nagrany/wgrany/ze starej wersji); podgląd mapy wybranego toru. OK → akcja albo
  `TrackDetailScreen`.
- `TrackDetailScreen` (`track_detail`): mapa + informacje + akcje „Zmień nazwę” (tekst),
  „Ustaw linie od nowa” (edytor na linii środka; nieaktywne bez linii środka), „Usuń tor”
  (dialog). Po usunięciu powrót do listy + toast.
- `TrackImportScreen(source: TrackSource)` (`list`): tory z nośnika; pusto → `source.status()`;
  co 2 s ponowne skanowanie, gdy pusto (pendrive włożony później). OK → `load` → nazwa
  unikalna (`unique_name`) → `save` → toast „Zaimportowano: <nazwa>” → powrót. Błąd → `InfoDialog`.
- `TrackRecordScreen` (`track_record`): „ready” (OK = start; brak fixa → ostrzeżenie w widoku,
  nagrywanie i tak czeka na fix) → „recording” (OK = stop). Stop: ślad < 200 m → `InfoDialog`
  „Za krótki przejazd…” i powrót do „ready”; inaczej `replace` na `GateEditorScreen`. ESC w
  „recording” → dialog „Przerwać nagrywanie?”.
- `GateEditorScreen` (`gate_editor`): kroki — „Linia start/meta”, potem „Bramka sektora 1…4”.
  ←→ przesuwa znacznik wzdłuż śladu o krok; ↑↓ zmienia krok (1 / 5 / 25 / 100 m, start 25 m);
  OK ustawia bramkę (po start/mecie znacznik startuje 100 m za ostatnią bramką); + kończy
  (gdy start/meta ustawiona; po 4 bramkach sektorów koniec automatycznie); ESC cofa ostatnią
  bramkę, na pierwszym kroku pyta „Porzucić nagrany tor?”. Długość bramek:
  `config.TRACK_GATE_LENGTH_M` (30 m). Koniec → `TextEntryScreen` „Nazwa toru” (domyślnie
  „Tor DD.MM”) → `build_track` → `save` → powrót do listy torów + toast „Zapisano tor: X”.
  Tryb „Ustaw linie od nowa” = ten sam edytor na linii środka istniejącego toru; koniec bez
  pytania o nazwę, zapis pod tym samym id.

### 6.4 Samochód (`CarListScreen`, `list`)
Wiersze: auta z `CarDirectory` (bez `hidden`), aktywne z tagiem `active`. Szczegóły: źródła
danych (OBD vLinker, RaceBox GPS, TPMS, CAN Pico, symulator), dla aktywnego auta liczba kanałów
i stan każdego źródła z `status()["sources"]` (ekran odświeża się sam). OK na innym aucie →
„Zmienić auto na X? Aplikacja uruchomi się ponownie.” → `selection.save(id)` →
`restarter.restart()`. OK na aktywnym → toast „To auto jest już wybrane”. Gdy auto wymusza
`CAR_PROFILE` (restart wróciłby do tego samego auta) → komunikat zamiast zmiany.

### 6.5 Sesje
`SessionListScreen` (`list`): Data, Typ (Jazda/Wyścig), Tor, Czas, Okr., Najlepsze; szczegóły:
auto, początek–koniec. OK → `SessionDetailScreen` (`list`): Okr., Czas, S1…Sn, „ważne”;
najlepsze okrążenie z tagiem `best`; pusto → „Brak okrążeń w tej sesji”. Bez usuwania sesji
(nie kasujemy danych z jazd).

### 6.6 Ustawienia (`SettingsScreen`, `menu`)
1. **Profil kierowcy** → `ProfilesScreen` (`list`): profile (aktywny `active`) + „+ Nowy
   profil”; OK na profilu → menu „Ustaw jako aktywny”, „Usuń” (dialog; nie aktywny, nie
   ostatni); „+ Nowy” → tekst.
2. **Układy zegarów** → `LayoutsScreen` (`list`): układy aktywnego profilu (nr, nazwa, moduły
   slotów) + „+ Nowy układ”; OK → menu „Edytuj zegary”, „Zmień nazwę”, „Usuń” (nie ostatni).
   „Edytuj zegary” → `LayoutEditorScreen` (`layout_editor`): ten układ na ekranie, edycja
   włączona (`dash.set_editable(True)`), wszystkie klawisze idą do zegarów (dzisiejsza edycja:
   OK slot, ↑↓ moduł, OK menu modułu…), z wyjątkiem: w spoczynku ESC/+ = zapis i wyjście,
   ↑↓/`config:*` w spoczynku ignorowane (edytor edytuje jeden układ).
3. **Progi alarmów** → `ChannelLimitsScreen` (`list`: kanał, jednostka, ostrzeżenie, alarm) →
   OK → `ValueEditScreen` (ostrzeżenie, alarm; krok z zakresu kanału) → zapis przez kontrolkę
   `limit` (polityka lokalne/zdalne bez zmian).
4. **Wiadomość do boksu** → `MenuScreen` z gotowymi wiadomościami (lista z
   `driver_messages.qml`) → wysyłka → toast „Wysłano”.

Porty (`backend/app/ports.py`, adaptery na istniejący `Dashboard`/`DriverManager`/kontrolki):

```python
class DashPort(Protocol):
    def send(self, action: str) -> None        # akcja zegarów (Dashboard.input_action)
    def ack_pending(self) -> bool              # alarm / flaga / wiadomość czeka na OK
    def set_editable(self, editable: bool) -> None
    def level(self) -> str                     # "rest" | "section" | "module"
    def open_layout(self, index: int) -> None
    def save_layout(self) -> None
class ProfilesPort(Protocol):  profiles() active() activate(name) create(name)->str|None delete(name)->str|None
class LayoutsPort(Protocol):   layouts()->[{name, modules}] active_index() add(name)->str|None rename(i, name)->str|None delete(i)->str|None
class LimitsPort(Protocol):    channels()->[{key,label,unit,warning,alarm,min,max,direction}] apply(key, warning, alarm)->str|None
class MessagesPort(Protocol):  presets()->list[str] send(text)->None
class StatusProvider(Protocol): status()->dict
```

Zmiany w `Dashboard` (tylko to, co potrzebne): flaga `editable` (w trybie OK nie zaznacza
slotu, + nie otwiera starych ustawień), `set_remote_router(fn)` — przyciski z pit-wallu idą
przez `ShellBridge` jak klawiatura, `rename_config` w `DriverManager`.

---

## 7. Samochód i restart (`backend/cars/`, `backend/app/restart.py`)

```python
@dataclass(frozen=True)
class CarInfo: id: str; name: str; sources: tuple[str, ...]; hidden: bool
class CarCatalog:  __init__(self, root); list(self, include_hidden=False) -> list[CarInfo]; get(self, car_id) -> CarInfo | None
class CarSelectionStore(Protocol): load() -> str | None; save(car_id) -> None
class JsonCarSelection:  __init__(self, path)          # car_selection.json, zapis atomowy, w .gitignore
def resolve_car(env: str | None, stored: str | None, default: str, catalog: CarCatalog) -> str
    # kolejność: zmienna CAR_PROFILE (gdy istnieje profil) > zapamiętany wybór > domyślne
class AppRestarter(Protocol): restart() -> None
class ExecRestarter:  __init__(self, cleanup)          # cleanup() (zatrzymanie usług, BLE!) → os.execv tego samego procesu (z -u)
```

`cars/sim.json` (`"hidden": true`, źródło `sim`) — auto do testów na biurku (start bez OBD i
RaceBoxa); nie pokazuje się na liście aut.

## 8. Wejście (`backend/inputs/`)

- Słownik akcji: dotychczasowe + `text:<znak>` (jeden drukowalny znak bez spacji), `text:space`,
  `text:backspace`. `is_action` je przyjmuje.
- Klawiatura czyta **wszystkie** podłączone klawiatury (klawiatura numeryczna i pełna naraz),
  każdą w osobnym wątku, nowe wykrywa co 2 s.
- Litery (Shift / CapsLock → wielkie), cyfry z górnego rzędu, spacja, `- _ . , ( ) / + = ' :` itp.
  (układ US), Prawy Alt + a c e l n o s x z → ą ć ę ł ń ó ś ź ż (z Shift wielkie).
- Backspace → `text:backspace` (poza polem tekstowym działa jak dotąd: ESC); cyfry 1–8 → `text:N`
  (poza polem: układ N). Klawiatura numeryczna bez zmian (KP5 OK, KP0 ESC, KP7/KP9 układ,
  KP+ menu, KPEnter OK).

## 9. QML (`car/shell/`, `car/DashWindow.qml`)

- `DashWindow.qml`: `DashContent` (widoczny dla `mode` i `layout_editor`) + `ShellView`
  (pozostałe strony, dialogi, toast) + `RaceStrip` (tryb wyścigu, 52 px u góry; zegary pod nim
  na 348 px).
- Styl: tokeny z `car/console/Theme.qml` (asfalt `#0A0E14`, panel `#141922`, „bone” `#E8EDF2`,
  „slate” `#5A6B7A`, bursztyn `#FFA51F`, czerwień `#D5261C`, zieleń `#35D07F`), Saira /
  Saira Condensed, **bez napisów wielkimi literami**. Menu to ekran postoju — kolory statusu
  (zielony/czerwony) wolno; pasek wyścigu jest czytany w jeździe — spokojny (bez kolorów, zieleń
  tylko ≤ 2 s jako potwierdzenie nowego najlepszego).
- Układ strony 1280×400: nagłówek 44 px (ścieżka „Menu › Tory › …” po lewej, auto · GPS · godzina
  po prawej), treść, pasek klawiszy 26 px (`hint`).
- `TimingBridge` (kontekst `timing`): `armed`, `trackName`, `lap`, `sectorCount`,
  `lapTimeText` (tyka 10 Hz), `lastLapText`, `bestLapText`, `deltaText`, `sectors: [{label,
  time, state}]` (state: "done" | "current" | "pending"), `newBest` (≤ 2 s po nowym najlepszym).

## 10. Złożenie w `main()`

1. Wybór auta: `resolve_car(os.environ.get("CAR_PROFILE"), JsonCarSelection.load(), …)`.
2. Źródła auta jak dziś (startują od razu — połączenie z autem i GPS-em to nie „tryb”).
3. `GpsFeed`, `GateLapTimer` (nieuzbrojony), `SqliteTrackRepository`, `UsbTrackSource`,
   `DriveStore(trigger_topic=None)`, `RawSampleRecorder` (gdy `RAW_SAMPLE_LOG`),
   `SessionManager([drive_store, raw])`, `SqliteSessionRepository`.
4. Bez starych `TrackProfileService`/`LapTimingService`.
5. `Navigator(HomeScreen)`, `ShellBridge` (kontekst `shell`), `TimingBridge` (kontekst `timing`),
   wejścia → `shell.input_action`, przyciski pit-wallu → ten sam router.
6. Zamknięcie: `navigator.close()` (kończy tryb i sesję) → zatrzymanie usług.

`obd_logs/obd_full_log.csv` (log trendu co 5 s) zostaje jak jest — to nie sesja.

## Założenia podjęte samodzielnie (do przejrzenia przez kierowcę)

1. W trybie ESC (gdy nie ma alarmu do potwierdzenia) i + otwierają pytanie „Zakończyć…?”;
   domyślnie „Nie”.
2. Długość bramek nagranego toru stała: 30 m (`TRACK_GATE_LENGTH_M`).
3. Zmiana auta = ponowne uruchomienie procesu (`execv`), ok. 3 s.
4. Stare nakładki (ustawienia, mapa z SNAP/SAVE) usunięte; stare ekrany profilu kierowcy,
   listy czujników i wiadomości przeniesione do nowych ekranów Ustawień.
5. Tory ze starej bazy przechodzą do nowej automatycznie (bez linii środka — działa pomiar
   czasu, nie ma mapy i delty, dopóki tor nie zostanie nagrany na nowo).
6. Import z pendrive’a przy konflikcie nazw tworzy kopię „Nazwa 2” (bez nadpisywania).
7. Wiadomość do boksu tylko z Ustawień (w trybie nie ma akcji poza zmianą układu).
8. Log trendu `obd_full_log.csv` dalej działa od startu aplikacji.
