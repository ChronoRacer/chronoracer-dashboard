# RaceBox jako źródło GPS w aucie — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Auto ma brać pozycję z **RaceBox Mini po BLE (25 Hz)** zamiast z modemu SIM7600 (którego NMEA jest wyłączone: `GPS_ENABLED=0`), publikując dokładnie te same tematy magistrali co dotychczasowy `NmeaGPSService`. Efekt widoczny bez żadnych zmian po stronie serwera i pit-wallu: `gps_latitude/gps_longitude` trafiają przez MQTT do pól `lat`/`lng` telemetrii, więc zakładka **GPS w apce serwerowej pokazuje aktualną pozycję**, a `LapTimingService` (przecięcia S/F i sektorów) dostaje 25 Hz zamiast 1 Hz.

**Architecture:** Nowy `backend/services/racebox_service.py`: (1) czyste funkcje — `decode_data_message(payload) -> dict` i `RaceBoxFramer` (składanie ramek UBX `B5 62 | FF 01 | len 80 | payload | 2 B sumy Fletchera` z porcji notyfikacji BLE) — testowane pytestem bez sprzętu; (2) `RaceBoxService` — wątek demona z własną pętlą `asyncio` i klientem `bleak`: skanuje (po adresie z konfiguracji, w razie braku po prefiksie nazwy), łączy się, subskrybuje notyfikacje charakterystyki NUS `6e400003-…`, dekoduje i publikuje na magistrali; przy rozłączeniu wznawia z narastającym opóźnieniem. Publikuje **te same tematy co `GPSService`/`NmeaGPSService`**, więc nic dalej w łańcuchu (StateStore → `mqtt_service._SCHEMA_MAP` → backend → socket.io → `GpsTab`) nie wymaga zmian.

**Tech Stack:** Python 3.11 + `bleak` 3.0.2 (już w `venv`), BlueZ 5.66; repo `~/dashboard_app`, gałąź `master`. Sprzęt zweryfikowany: `RaceBox Mini 1221408739`, `C4:31:08:6A:C9:B8`, 24,7 Hz (`tools/racebox_probe.py`).

**Spec:**
- R1. Tematy publikowane (identycznie jak `NmeaGPSService`): `sensor/gps_latitude`, `sensor/gps_longitude` (stopnie dziesiętne), `sensor/gps_speed` (km/h), `sensor/gps_heading` (°), `sensor/gps_altitude` (m n.p.m.), `sensor/gps_sats`, `sensor/gps_hdop`, `event/gps_fix` (`{fix: bool, quality: int, sats: int, hdop: float}`).
- R2. **Pozycja tylko z fixem**: `gps_latitude`/`gps_longitude` publikowane wyłącznie gdy `fix >= 2` (RaceBox: 2 = 2D, 3 = 3D). Bez fixa publikowane są mimo to `gps_sats`, `gps_hdop` i `event/gps_fix` (żeby diagnostyka widziała stan), a prędkość/kurs pomijane.
- R3. `gps_hdop` niesie **PDOP** z RaceBoxa (urządzenie nie podaje HDOP) — udokumentować w docstringu; `LapTimingService` używa tej wartości jako bramki jakości, więc semantyka „mniej = lepiej" się zgadza.
- R4. Odporność: brak urządzenia w zasięgu / rozłączenie → log raz na próbę, ponowne skanowanie z opóźnieniem `2 s → 4 → 8 → maks. 30 s`; `stop()` kończy pętlę i rozłącza w ≤ 3 s; wyjątki z `bleak` nie mogą wywrócić apki.
- R5. Konfiguracja w `backend/config.py`: `RACEBOX_ENABLED` (env `RACEBOX_ENABLED`, domyślnie `"1"`), `RACEBOX_ADDRESS` (env, domyślnie `"C4:31:08:6A:C9:B8"`, pusty ⇒ szukaj po nazwie), `RACEBOX_NAME_PREFIX = "RaceBox"`, `RACEBOX_LOG_EVERY = 5.0` (co ile sekund linia statusu w logu).
- R6. `main.py`: uruchomienie obok pozostałych usług, dopisanie do `_cleanup_services`; gdy `RACEBOX_ENABLED` i `GPS_ENABLED` są jednocześnie włączone → log ostrzegawczy (dwa źródła tych samych tematów), ale bez blokowania.
- R7. Katalog czujników: `gps_latitude/longitude/speed/heading/altitude/hdop/sats` zmienić ze `status: "disabled"` na `"live"` (mamy realne źródło) — to samo widzi pit-wall w `definitions`.
- R8. Wydajność: publikacja pełnych 25 Hz; parametr `publish_every: int = 1` (co która ramka trafia na magistralę) na wypadek, gdyby trzeba było zredukować obciążenie. Log statusu nie częściej niż `RACEBOX_LOG_EVERY`.

## Global Constraints
- Interpreter zawsze `./venv/bin/python`; testy `./venv/bin/python -m pytest -q` (obecnie 156 przechodzi) — muszą przechodzić po zadaniu.
- **Nie wolno** trzymać otwartego połączenia z RaceBoxem z innego procesu podczas testów apki (urządzenie przyjmuje jedno połączenie naraz) — zamknąć `racebox_probe.py` przed startem apki.
- Restart apki na Pi jest dozwolony: `pkill -f "venv/bin/python main.py"` (osobna komenda!), `start-dashboard.sh` z autostartu podnosi ją w ~5 s; logi w `app.log`.
- Pliki runtime (`driver_profiles.json*`, `race_config.json`, `sensor_profiles.json`, `inbox.json`, `ui_settings.json`) nigdy do commita.
- Commit trailer dokładnie:
  ```
  Co-Authored-By: Claude Opus 5 (1M context) <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_0175aFJVtLCskW12SvZ5V5zS
  ```

## File Structure
| plik | odpowiedzialność |
|---|---|
| `backend/services/racebox_service.py` | `decode_data_message`, `RaceBoxFramer`, `RaceBoxService` |
| `tests/test_racebox.py` | dekoder (wartości i jednostki), framer (porcje, śmieci, zła suma kontrolna), reguła „bez fixa nie ma pozycji" |
| `backend/config.py` | `RACEBOX_*` |
| `main.py` | start/stop usługi, ostrzeżenie o dwóch źródłach |
| `backend/sensor_catalog.py` | `gps_*` → `status: "live"` |

---

### Task 1: `RaceBoxService` + testy + wpięcie

**Interfaces:**
```python
def decode_data_message(payload: bytes) -> dict:
    """80-bajtowy payload RaceBoxa → {utc, itow_ms, fix, sats, lat, lon, alt_m,
    speed_kmh, heading_deg, hacc_m, vacc_m, pdop, battery_pct, charging,
    g (x,y,z), rot (x,y,z)} w jednostkach SI/ludzkich."""

class RaceBoxFramer:
    def __init__(self, on_packet: Callable[[bytes], None]) -> None: ...
    def feed(self, chunk: bytes) -> None:
        """Skleja porcje notyfikacji, weryfikuje sumę Fletchera, oddaje payloady
        wiadomości (class 0xFF, id 0x01, len 80). Śmieci przed nagłówkiem pomija."""

def bus_updates(msg: dict) -> list[tuple[str, object]]:
    """Czysta funkcja: zdekodowana ramka → lista (topic, data) do publikacji (R1, R2)."""

class RaceBoxService:
    def __init__(self, bus, address: str | None = None, name_prefix: str = "RaceBox",
                 publish_every: int = 1, log_every: float = 5.0) -> None: ...
    def start(self) -> None: ...   # wątek demona z pętlą asyncio
    def stop(self) -> None: ...
    @property
    def connected(self) -> bool: ...
```
Testy (bez sprzętu): zbuduj payload `struct.pack`iem i sprawdź dekoder (lat/lon 1e-7°, prędkość mm/s → km/h, kurs 1e-5°, PDOP 0,01, bateria: bit 7 = ładowanie, g w mg → g); framer: ramka podzielona na 3 porcje, ramka poprzedzona śmieciami, ramka ze złą sumą kontrolną (odrzucona), dwie ramki w jednej porcji; `bus_updates`: `fix=0` → brak `gps_latitude/longitude/gps_speed`, jest `event/gps_fix` i `gps_sats`; `fix=3` → komplet.

- [ ] **Step 1 (TDD):** `tests/test_racebox.py` → RED → `decode_data_message`, `RaceBoxFramer`, `bus_updates` → GREEN.
- [ ] **Step 2:** `RaceBoxService` (wątek + `bleak`, reconnect wg R4, log statusu wg R5), `config.py`, `main.py`, katalog czujników.
- [ ] **Step 3: weryfikacja na sprzęcie** — upewnij się, że żaden inny proces nie trzyma RaceBoxa; `pkill -f "venv/bin/python main.py"`; po ~10 s sprawdź `app.log`: linia `[racebox] connected …` i statusy z `fix/sats`. Jeśli nie ma fixa (w budynku), zanotuj to w raporcie i podaj, ile satelitów widzi po 60 s — pozycja pojawi się dopiero z widokiem nieba.
- [ ] **Step 4:** pełny `pytest -q`, commit `"racebox: 25 Hz BLE GPS source publishing the standard gps_* bus topics"`.

## Verification
1. `pytest -q` zielone (156 + nowe).
2. `app.log` pokazuje połączenie z RaceBoxem i cykliczny status; brak wyjątków po rozłączeniu urządzenia (test: wyłącz RaceBox na chwilę — usługa ma wrócić sama).
3. Po fixie: `gps_latitude/longitude` w telemetrii MQTT → zakładka **GPS** w pit-wallu pokazuje pozycję (weryfikacja końcowa po stronie kontrolera).
