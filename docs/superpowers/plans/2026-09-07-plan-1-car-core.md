# Konsola — Plan 1: auto, warstwa logiki (Python) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Dostarczyć w `~/dashboard_app` całą logikę, której nowy tryb Konsola potrzebuje po stronie Pythona — rejestr modułów 1–7 z migracją profili, ujednolicone progi, statystyki historii, prognozę, werdykt, skrzynkę wiadomości, nowe komendy MQTT, rozszerzone `display_state`, wiersze diagnostyki — plus infrastrukturę testów (pytest) i harness renderu QML offscreen z fałszywym backendem.

**Architecture:** Nowa logika to małe, czyste moduły w `backend/` (funkcje bez Qt, testowane pytest), wpinane do istniejących klas `Dashboard`/`AdminBackend` w `main.py` przez cienkie właściwości i sloty. Historia korzysta z istniejącego `ChartDataService`. Żaden plik QML nie zmienia się w tym planie (to Plan 2); `display_state` dostaje wyłącznie nowe pola.

**Tech Stack:** Python 3.11.2, PySide6 6.8.0.2 (`./venv`), pytest 9.1 (`./venv/bin/python -m pytest -q`), paho-mqtt (istniejące), JSON pliki stanu w katalogu repo.

**Spec:** `docs/superpowers/specs/2026-09-07-console-dash-design.md` (sekcje §2 kontekst, §3.4, §3.7, §3.8, §3.10, §3.11, §7).

## Global Constraints

- Katalog roboczy: `/home/alpaca/dashboard_app`; commity prosto na `master`; przed pierwszym commitem tag `legacy-dash-2026-09-06` już istnieje (nie tworzyć ponownie).
- Interpreter: **zawsze** `./venv/bin/python` (nie `.venv`, nie systemowy). Testy: `./venv/bin/python -m pytest -q` z katalogu repo. Kompilacja: `./venv/bin/python -m py_compile main.py backend/*.py backend/services/*.py`.
- Brak nowych zależności poza już zainstalowanym `pytest`.
- `main.py` importuje się bez uruchamiania aplikacji (`if __name__ == "__main__": main()`); testy mogą importować `main`, ale nie mogą tworzyć `QGuiApplication` poza `tools/render_console.py`.
- Pliki QML w `car/` **nie są modyfikowane** w tym planie. `_MODULE_FILES` i jego duplikaty w `main.py` zostają zastąpione rejestrem, ale ładowanie starych plików QML musi dalej działać (aplikacja ma się uruchamiać po każdym zadaniu — `DashContent.qml` nadal ładuje moduły po **starych** nazwach plików; rejestr mapuje nowe id na te same pliki do czasu Planu 2).
- Numeracja modułów: `1 nadzor, 2 jeden, 3 dwa, 4 cztery, 5 szesc, 6 opony, 7 wyscig`. Kolejność przewijania = `[1,2,3,4,5,6,7]`. Migracja starych indeksów: `0→1, 4→1 (style 2), 7→2, 8→3, 6→4, 3→5, 2→5 (style 2), 1→6, 5→7`.
- Tokeny tekstu werdyktu (dokładnie): `"Wszystko w normie"`, `"Polecenie z boksu czeka na wykonanie"`, `"Boks potwierdził — {text}"`; poziomy `calm|watch|alarm|call`; tekst ≤ 60 znaków (ucinany do 59 + `…`).
- Nowe pola `display_state`: `mode="console"`, `view`, `verdict{level,text}`, `takeover{id,kind,text,state}|None`, `night`, `cycleOrder`, `moduleRegistry`, `slots[i].config.style`; wszystkie dotychczasowe pola bez zmian, `panels` długość 3.
- Nazwy komend MQTT (małe litery): `tire_targets`, `fuel_per_lap`, `pit_target`, `view`, `night`. Nazwy widoków: `overview|pit|stint|stop|diag`.
- Zapisy plików stanu atomowe (`tmp` + `os.replace`), jak `AdminBackend._save_race_config`.
- Każdy commit z trailerem:
  ```
  Co-Authored-By: Claude Fable 5.1 <noreply@anthropic.com>
  Claude-Session: https://claude.ai/code/session_0175aFJVtLCskW12SvZ5V5zS
  ```

---

## File Structure

| plik | odpowiedzialność |
|---|---|
| `tests/conftest.py` | env offscreen, `sys.path`, fixture `tmp_repo` (tymczasowy CWD z plikami JSON) |
| `tests/test_*.py` | jeden plik testów na moduł logiki |
| `backend/fonts.py` | rejestracja TTF w `QFontDatabase`, zwraca listę rodzin |
| `assets/fonts/Saira*.ttf` | 7 plików z `docs/design/fonts/` |
| `backend/modules.py` | rejestr modułów 1–7, kolejność cyklu, migracja indeksów |
| `backend/services/driver_manager.py` | migracja profili do `version: 2`, `style` w konfiguracji slotu |
| `backend/thresholds.py` | `threshold_for(key, profiles, obd_profiles)` |
| `backend/sensor_profiles.py` | domyślne pola `warningHi/alarmHi` dla TPMS + scalanie brakujących pól |
| `backend/services/chart_service.py` | `stats(key, window_secs)` |
| `backend/projection.py` | `slope_per_min`, `eta_minutes`, `drift_significant` |
| `backend/verdict.py` | `compute_verdict(channels, takeover, race)` |
| `backend/inbox.py` | klasa `Inbox` (wpisy, ack, done, persist) |
| `backend/ui_settings.py` | `load_ui_settings()/save_ui_settings()` (`night`) |
| `backend/display_state.py` | `build_display_state(...)` — czysta funkcja składająca słownik |
| `backend/diag.py` | `diag_rows(...)` — czysta funkcja wierszy diagnostyki |
| `backend/services/mqtt_service.py` | nowe komendy → zdarzenia szyny; `outbox_depth()` |
| `main.py` | wpięcia: właściwości/sloty `Dashboard` i `AdminBackend`, rejestr zamiast `_MODULE_FILES` |
| `tools/fake_backend.py` | `FakeDashboard`, `FakeAdmin` (QObject) sterowane scenariuszem JSON |
| `tools/render_console.py` | render dowolnego QML do PNG offscreen z fałszywym backendem |
| `docs/design/scenarios/*.json` | scenariusze danych do renderów |

---

### Task 1: Szkielet testów i fonty

**Files:**
- Create: `tests/__init__.py` (pusty), `tests/conftest.py`, `tests/test_fonts.py`
- Create: `backend/fonts.py`
- Copy: `docs/design/fonts/Saira-400.ttf … SairaCondensed-700.ttf` → `assets/fonts/`
- Modify: `main.py:2146-2152` (rejestracja fontów)

**Interfaces:**
- Produces: `backend.fonts.register_fonts(base_dir: str) -> list[str]` — rejestruje wszystkie `*.ttf` z `<base_dir>/assets/fonts`, zwraca posortowaną listę rodzin (`QFontDatabase.applicationFontFamilies`). Wymaga istniejącej `QGuiApplication`/`QCoreApplication`.
- Produces: fixture pytest `qapp` (session) — `QGuiApplication` offscreen.

- [ ] **Step 1: conftest + failing test**

`tests/conftest.py`:
```python
import os, sys, pathlib
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
REPO = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import pytest

@pytest.fixture(scope="session")
def qapp():
    from PySide6.QtGui import QGuiApplication
    app = QGuiApplication.instance() or QGuiApplication([])
    yield app

@pytest.fixture
def tmp_repo(tmp_path, monkeypatch):
    """CWD z pustym katalogiem — moduły zapisują pliki JSON względem CWD."""
    monkeypatch.chdir(tmp_path)
    return tmp_path
```

`tests/test_fonts.py`:
```python
def test_register_fonts_returns_saira_families(qapp):
    from backend.fonts import register_fonts
    fams = register_fonts(str(__import__("tests.conftest", fromlist=["REPO"]).REPO))
    assert "Saira" in fams
    assert "Saira Condensed" in fams
    assert any(f.startswith("Saira Condensed") and "SemiBold" in f for f in fams)
```

- [ ] **Step 2: run, expect ImportError**

Run: `./venv/bin/python -m pytest -q tests/test_fonts.py`
Expected: FAIL `ModuleNotFoundError: No module named 'backend.fonts'`

- [ ] **Step 3: copy fonts, implement**

```bash
cp docs/design/fonts/*.ttf assets/fonts/
```

`backend/fonts.py`:
```python
"""Rejestracja fontów aplikacji (Saira + Aspire) w QFontDatabase."""
import glob, os
from PySide6.QtGui import QFontDatabase


def register_fonts(base_dir: str) -> list[str]:
    families: set[str] = set()
    for path in sorted(glob.glob(os.path.join(base_dir, "assets", "fonts", "*.ttf"))):
        fid = QFontDatabase.addApplicationFont(path)
        if fid < 0:
            print(f"[fonts] failed to load {path}")
            continue
        families.update(QFontDatabase.applicationFontFamilies(fid))
    return sorted(families)
```

W `main.py` zastąpić blok `main.py:2146-2152` (ładowanie `AspireSCBlackOblique-Regular.ttf`) wywołaniem:
```python
    from backend.fonts import register_fonts
    print("[fonts]", register_fonts(os.path.dirname(os.path.abspath(__file__))))
```
(Aspire jest w tym samym katalogu, więc nadal się ładuje.)

- [ ] **Step 4: run tests + py_compile**

Run: `./venv/bin/python -m pytest -q tests/test_fonts.py && ./venv/bin/python -m py_compile main.py backend/fonts.py`
Expected: `1 passed`

- [ ] **Step 5: Commit**

```bash
git add tests backend/fonts.py assets/fonts main.py
git commit -m "test scaffold + Saira fonts registered at startup"
```

---

### Task 2: Rejestr modułów

**Files:**
- Create: `backend/modules.py`, `tests/test_modules.py`
- Modify: `main.py:64-70` (`_MODULE_FILES`), `main.py:645-653` (`_apply_profile`), `main.py:679-700` (`_capture_current_slots`)

**Interfaces:**
- Produces:
  ```python
  MODULES: list[dict]  # [{"id":1,"name":"nadzor","file":"single_gauge.qml","legacyFile":..., "styles":2,"configKind":"single"}, ...]
  CYCLE_ORDER: list[int]  # [1,2,3,4,5,6,7]
  def module_by_id(mid: int) -> dict            # KeyError gdy brak
  def module_id_for_file(basename: str) -> int  # po "file" LUB "legacyFile"; 0 gdy nieznany
  def migrate_legacy_slot(old_module: int) -> tuple[int, int]  # (new_id, style)
  def registry_for_qml() -> list[dict]          # [{"id","name","styles","file"}]
  ```
- Uwaga: do czasu Planu 2 `file` wskazuje **stare** pliki QML, żeby `DashContent.qml` dalej działał: `1→single_gauge.qml, 2→single_gauge_v2.qml, 3→two_slot.qml, 4→four_gauges.qml, 5→six_data.qml, 6→tire_pressure.qml, 7→race_info.qml`. Plan 2 podmieni na `console/modules/*.qml`. Pole `legacyFile` = ten sam plik (dla `module_id_for_file`), a dodatkowo `temp_bars.qml`→5 i `QML/LiveChart.qml`→1 rozpoznawane przez `LEGACY_FILE_TO_ID`.

- [ ] **Step 1: failing tests**

`tests/test_modules.py`:
```python
import pytest
from backend import modules as M

def test_registry_has_seven_modules_in_cycle_order():
    assert [m["id"] for m in M.MODULES] == [1, 2, 3, 4, 5, 6, 7]
    assert M.CYCLE_ORDER == [1, 2, 3, 4, 5, 6, 7]
    assert [m["name"] for m in M.MODULES] == ["nadzor", "jeden", "dwa", "cztery", "szesc", "opony", "wyscig"]

def test_styles_per_module():
    assert {m["id"]: m["styles"] for m in M.MODULES} == {1: 2, 2: 3, 3: 2, 4: 1, 5: 2, 6: 1, 7: 1}

def test_config_kind():
    assert M.module_by_id(1)["configKind"] == "single"
    assert M.module_by_id(3)["configKind"] == "pair"
    assert M.module_by_id(4)["configKind"] == "multi4"
    assert M.module_by_id(5)["configKind"] == "multi6"
    assert M.module_by_id(6)["configKind"] == "none"
    assert M.module_by_id(7)["configKind"] == "none"

@pytest.mark.parametrize("old,new", [(0,(1,1)),(4,(1,2)),(7,(2,1)),(8,(3,1)),(6,(4,1)),(3,(5,1)),(2,(5,2)),(1,(6,1)),(5,(7,1))])
def test_migrate_legacy_slot(old, new):
    assert M.migrate_legacy_slot(old) == new

def test_migrate_unknown_index_falls_back_to_module_1():
    assert M.migrate_legacy_slot(42) == (1, 1)

def test_module_id_for_file_accepts_legacy_names():
    assert M.module_id_for_file("temp_bars.qml") == 5
    assert M.module_id_for_file("LiveChart.qml") == 1
    assert M.module_id_for_file("race_info.qml") == 7
    assert M.module_id_for_file("nope.qml") == 0

def test_registry_for_qml_is_plain_dicts():
    r = M.registry_for_qml()
    assert r[0] == {"id": 1, "name": "nadzor", "styles": 2, "file": M.module_by_id(1)["file"]}
```

- [ ] **Step 2: run → ModuleNotFoundError**

Run: `./venv/bin/python -m pytest -q tests/test_modules.py`

- [ ] **Step 3: implement `backend/modules.py`**

```python
"""Rejestr modułów slotów: jedna tablica zamiast czterech zduplikowanych list."""

MODULES = [
    {"id": 1, "name": "nadzor", "file": "single_gauge.qml",    "styles": 2, "configKind": "single"},
    {"id": 2, "name": "jeden",  "file": "single_gauge_v2.qml", "styles": 3, "configKind": "single"},
    {"id": 3, "name": "dwa",    "file": "two_slot.qml",        "styles": 2, "configKind": "pair"},
    {"id": 4, "name": "cztery", "file": "four_gauges.qml",     "styles": 1, "configKind": "multi4"},
    {"id": 5, "name": "szesc",  "file": "six_data.qml",        "styles": 2, "configKind": "multi6"},
    {"id": 6, "name": "opony",  "file": "tire_pressure.qml",   "styles": 1, "configKind": "none"},
    {"id": 7, "name": "wyscig", "file": "race_info.qml",       "styles": 1, "configKind": "none"},
]
CYCLE_ORDER = [m["id"] for m in MODULES]

_LEGACY = {0: (1, 1), 4: (1, 2), 7: (2, 1), 8: (3, 1), 6: (4, 1), 3: (5, 1), 2: (5, 2), 1: (6, 1), 5: (7, 1)}
LEGACY_FILE_TO_ID = {"temp_bars.qml": 5, "LiveChart.qml": 1}
_BY_ID = {m["id"]: m for m in MODULES}


def module_by_id(mid: int) -> dict:
    return _BY_ID[int(mid)]


def module_id_for_file(basename: str) -> int:
    name = basename.rsplit("/", 1)[-1]
    for m in MODULES:
        if m["file"].rsplit("/", 1)[-1] == name:
            return m["id"]
    return LEGACY_FILE_TO_ID.get(name, 0)


def migrate_legacy_slot(old_module: int) -> tuple[int, int]:
    return _LEGACY.get(int(old_module), (1, 1))


def registry_for_qml() -> list[dict]:
    return [{"id": m["id"], "name": m["name"], "styles": m["styles"], "file": m["file"]} for m in MODULES]
```

W `main.py`:
- usunąć `_MODULE_FILES` (`main.py:64-70`) i `_N_MODULES`; dodać `from backend.modules import MODULES, CYCLE_ORDER, module_by_id, module_id_for_file, registry_for_qml`; `_N_MODULES = len(MODULES)`.
- `_apply_profile` (`main.py:645-670`): `modules = [...]` zastąpić przez `module_by_id(slot["module"])["file"]`; przy braku (KeyError) użyć modułu 1.
- `_capture_current_slots` (`main.py:679-700`): rozpoznawanie źródła loadera przez `module_id_for_file(basename)`, fallback `1`.
- `_build_display_state` (`main.py:736-739`): `moduleName = module_by_id(midx)["name"]` (fallback `str(midx)`).
- `handle_button` LEVEL_SECTION `Up/Down` (`main.py:967-977`): cykl po `CYCLE_ORDER` — `_sectionSensorSelection[sel]` trzyma **id modułu**; przejście: `i = CYCLE_ORDER.index(cur)`, `cur = CYCLE_ORDER[(i∓1) % len]`.
- `DashContent.qml` czyta `dashboard.sectionSensorSelection` jako indeks do własnej listy 0–8 — żeby stary QML działał do Planu 2, dodać w `Dashboard` właściwość `@Property("QVariantList", notify=selectionChanged) sectionSensorSelection` zwracającą **stare indeksy** przez odwrotną mapę (`{1:0, 2:7, 3:8, 4:6, 5:3, 6:1, 7:5}`), a nową listę id wystawić jako `sectionModuleIds`. (Plan 2 usuwa mapę.)
- Nowa właściwość `@Property("QVariantList", constant=True) moduleRegistry` → `registry_for_qml()`; `@Property("QVariantList", constant=True) cycleOrder`.

- [ ] **Step 4: tests + compile + smoke import**

Run: `./venv/bin/python -m pytest -q tests/test_modules.py && ./venv/bin/python -m py_compile main.py && ./venv/bin/python -c "import main; print('import ok')"`

- [ ] **Step 5: Commit** — `git add backend/modules.py tests/test_modules.py main.py && git commit -m "module registry 1–7 replaces the four duplicated module lists"`

---

### Task 3: Migracja profili i `style` w konfiguracji slotu

**Files:**
- Modify: `backend/services/driver_manager.py:31-36` (`_DEFAULT_SLOTS`), `:60-92` (`_load`/`_save`), `:213-225` (`save_slot_configs`)
- Modify: `main.py:672-723` (`_capture_current_slots` — odczyt `style`), `main.py:843-875` (`_restore_sensor_keys` — zapis `style`)
- Create: `tests/test_driver_profiles_migration.py`, `tests/fixtures/driver_profiles_v1.json` (kopia bieżącego `driver_profiles.json` z repo, wersja bez `version`)

**Interfaces:**
- Produces: plik `driver_profiles.json` z `"version": 2`; slot `{"module": 1..7, "config": {..., "style": int}}`; `DriverManager.load_version() -> int`.
- Consumes: `backend.modules.migrate_legacy_slot`, `sensor_profiles.get_sensor_list_for_qml()` (do zamiany indeksów `sensors` na klucze).

- [ ] **Step 1: fixture + failing tests**

Skopiować `driver_profiles.json` → `tests/fixtures/driver_profiles_v1.json`. Do fixture dopisać profil kontrolny:
```json
"LEGACY_CHECK": {"activeConfig": 0, "configs": [{"name": "Default", "slots": [
  {"module": 4, "config": {"sensorKey": "obd_coolant_temp"}},
  {"module": 2, "config": {"sensors": [0, 1, 2, 3, 4, 5]}},
  {"module": 8, "config": {"sensorKeyA": "obd_rpm", "sensorKeyB": "obd_map"}}]}]}
```

`tests/test_driver_profiles_migration.py`:
```python
import json, shutil, pathlib
FIX = pathlib.Path(__file__).parent / "fixtures" / "driver_profiles_v1.json"

def _mgr(tmp_repo):
    shutil.copy(FIX, tmp_repo / "driver_profiles.json")
    from backend.services.driver_manager import DriverManager
    return DriverManager()

def test_migration_writes_version_2_and_backup(tmp_repo):
    _mgr(tmp_repo)
    data = json.loads((tmp_repo / "driver_profiles.json").read_text())
    assert data["version"] == 2
    assert (tmp_repo / "driver_profiles.json.pre-v2").exists()

def test_legacy_indices_are_remapped_with_style(tmp_repo):
    m = _mgr(tmp_repo)
    slots = m.get_slot_configs("LEGACY_CHECK")
    assert slots[0]["module"] == 1 and slots[0]["config"]["style"] == 2      # LiveChart → nadzor styl 2
    assert slots[1]["module"] == 5 and slots[1]["config"]["style"] == 2      # temp_bars → szesc styl 2
    assert slots[2]["module"] == 3 and slots[2]["config"]["sensorKeyA"] == "obd_rpm"

def test_numeric_sensors_become_keys(tmp_repo):
    m = _mgr(tmp_repo)
    sensors = m.get_slot_configs("LEGACY_CHECK")[1]["config"]["sensors"]
    assert all(isinstance(s, str) for s in sensors) and len(sensors) == 6

def test_default_profile_after_migration_uses_new_ids(tmp_repo):
    m = _mgr(tmp_repo)
    assert [s["module"] for s in m.get_slot_configs("Default")] == [1, 7, 4]

def test_migration_is_idempotent(tmp_repo):
    _mgr(tmp_repo)
    before = (tmp_repo / "driver_profiles.json").read_text()
    from backend.services.driver_manager import DriverManager
    DriverManager()
    assert (tmp_repo / "driver_profiles.json").read_text() == before

def test_save_slot_configs_keeps_style(tmp_repo):
    m = _mgr(tmp_repo)
    m.save_slot_configs("Default", [{"module": 2, "config": {"sensorKey": "obd_rpm", "style": 3}}] * 3)
    assert m.get_slot_configs("Default")[0]["config"]["style"] == 3

def test_new_file_is_created_at_version_2(tmp_repo):
    from backend.services.driver_manager import DriverManager, _DEFAULT_SLOTS
    DriverManager()
    data = json.loads((tmp_repo / "driver_profiles.json").read_text())
    assert data["version"] == 2
    assert [s["module"] for s in _DEFAULT_SLOTS] == [1, 7, 4]
```

- [ ] **Step 2: run → failures (`version` KeyError, stare indeksy)**

- [ ] **Step 3: implement**

W `driver_manager.py`:
```python
PROFILE_VERSION = 2
_DEFAULT_SLOTS = [
    {"module": 1, "config": {"sensorKey": "obd_coolant_temp", "style": 1}},
    {"module": 7, "config": {}},
    {"module": 4, "config": {"sensors": ["obd_rpm", "obd_throttle_pos", "obd_coolant_temp", "obd_intake_temp"]}},
]

def _migrate_v1_to_v2(data: dict) -> dict:
    from backend.modules import migrate_legacy_slot
    from backend.sensor_profiles import get_sensor_list_for_qml
    idx_to_key = {p["sensorIndex"]: p["key"] for p in get_sensor_list_for_qml()}
    for profile in data.get("profiles", {}).values():
        for cfg in profile.get("configs", []):
            for slot in cfg.get("slots", []):
                new_id, style = migrate_legacy_slot(slot.get("module", 0))
                slot["module"] = new_id
                conf = slot.setdefault("config", {})
                conf.setdefault("style", style)
                if isinstance(conf.get("sensors"), list):
                    conf["sensors"] = [idx_to_key.get(s, str(s)) if isinstance(s, int) else s for s in conf["sensors"]]
    data["version"] = PROFILE_VERSION
    return data
```
W `_load()` po istniejącej migracji `slots→configs`: jeśli `data.get("version", 1) < 2` → skopiować plik do `driver_profiles.json.pre-v2` (jeśli kopii nie ma), `_migrate_v1_to_v2`, `changed = True`. Nowy plik (brak): `{"version": 2, "activeProfile": "Default", "profiles": {...}}`. `_save()` zawsze zapisuje `version` i atomowo (`tmp` + `os.replace`). `save_slot_configs` — `copy.deepcopy(slots)` bez filtrowania kluczy (style przechodzi).

W `main.py`:
- `_capture_current_slots`: po `sensors` dodać `style = item.property("style")`; jeśli `isinstance(style, int) and style >= 1` → `config_dict["style"] = style`.
- `_restore_sensor_keys`: dla każdego slotu, jeśli `cfg.get("style")` i element ma właściwość `style` → `item.setProperty("style", int(cfg["style"]))`. (Stare moduły nie mają `style` — `setProperty` na nieistniejącą właściwość zwraca False, ignorować.)

- [ ] **Step 4: run** `./venv/bin/python -m pytest -q tests/test_driver_profiles_migration.py tests/test_modules.py && ./venv/bin/python -m py_compile main.py backend/services/driver_manager.py`

- [ ] **Step 5: Commit** — `git commit -am "driver profiles v2: modules 1–7, style per slot, one-time migration with backup"` (plus `git add tests/fixtures`)

---

### Task 4: Ujednolicone progi

**Files:**
- Create: `backend/thresholds.py`, `tests/test_thresholds.py`
- Modify: `backend/sensor_profiles.py` (`DEFAULT_SENSOR_PROFILES` — TPMS `warningHi/alarmHi`; `load_sensor_profiles` — uzupełnianie brakujących pól), `main.py` (slot `thresholdFor`)

**Interfaces:**
- Produces:
  ```python
  def threshold_for(key: str, profiles: dict, obd_profiles: list[dict]) -> dict | None
  # -> {"min","max","warning","alarm","direction","warningHi","alarmHi","unit","label"}; wartości None gdy brak; None gdy klucz nieznany
  ```
  `Dashboard.thresholdFor(key) -> QVariantMap` (pusty dict gdy None).
- Consumes: `sensor_profiles.load_sensor_profiles()`, `sensor_catalog.obd_gauge_profiles()`, sentinel `_NA = 10**9`.

- [ ] **Step 1: failing tests**

```python
from backend.thresholds import threshold_for

OBD = [{"key": "obd_coolant_temp", "name": "Coolant", "unit": "°C", "min": 40, "max": 130,
        "warning": 105, "alarm": 113, "alarmDirection": "high", "displayName": "Coolant", "sensorIndex": -1, "byKey": True},
       {"key": "obd_map", "name": "MAP", "unit": "kPa", "min": 0, "max": 110,
        "warning": 10**9, "alarm": 10**9, "alarmDirection": "high", "displayName": "MAP", "sensorIndex": -1, "byKey": True}]
PROF = {"oil_pressure": {"displayName": "Oil Pressure", "unit": "bar", "min": 0, "warning": 1.5, "alarm": 0.8, "max": 7, "alarmDirection": "low"},
        "tire_pressure_fl": {"displayName": "Tire FL", "unit": "bar", "min": 1.4, "warning": 1.8, "alarm": 1.6, "max": 2.8,
                             "alarmDirection": "low", "warningHi": 2.4, "alarmHi": 2.6}}

def test_registry_low_direction():
    t = threshold_for("oil_pressure", PROF, OBD)
    assert t["direction"] == "low" and t["warning"] == 1.5 and t["alarm"] == 0.8 and t["warningHi"] is None

def test_obd_sentinel_becomes_none():
    t = threshold_for("obd_map", PROF, OBD)
    assert t["warning"] is None and t["alarm"] is None and t["min"] == 0 and t["max"] == 110

def test_obd_real_thresholds():
    assert threshold_for("obd_coolant_temp", PROF, OBD)["alarm"] == 113

def test_two_sided_tpms():
    t = threshold_for("tire_pressure_fl", PROF, OBD)
    assert (t["warning"], t["alarm"], t["warningHi"], t["alarmHi"]) == (1.8, 1.6, 2.4, 2.6)

def test_unknown_key():
    assert threshold_for("nope", PROF, OBD) is None

def test_defaults_have_two_sided_tpms():
    from backend.sensor_profiles import DEFAULT_SENSOR_PROFILES as D
    for pos in ("fl", "fr", "rl", "rr"):
        p = D[f"tire_pressure_{pos}"]
        assert p["warningHi"] == 2.4 and p["alarmHi"] == 2.6

def test_load_fills_missing_fields_from_defaults(tmp_repo):
    import json
    from backend.sensor_profiles import DEFAULT_SENSOR_PROFILES, load_sensor_profiles
    old = {k: {kk: vv for kk, vv in v.items() if kk not in ("warningHi", "alarmHi")} for k, v in DEFAULT_SENSOR_PROFILES.items()}
    (tmp_repo / "sensor_profiles.json").write_text(json.dumps(old))
    assert load_sensor_profiles()["tire_pressure_rr"]["alarmHi"] == 2.6
```

- [ ] **Step 2: run → ImportError / KeyError**

- [ ] **Step 3: implement**

`backend/thresholds.py`:
```python
_NA_LIMIT = 1e8

def _clean(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if abs(f) >= _NA_LIMIT else f

def threshold_for(key, profiles, obd_profiles):
    src = profiles.get(key)
    if src is None:
        src = next((p for p in obd_profiles if p.get("key") == key), None)
    if src is None:
        return None
    return {
        "label": src.get("displayName") or src.get("name") or key,
        "unit": src.get("unit", ""),
        "min": _clean(src.get("min")), "max": _clean(src.get("max")),
        "warning": _clean(src.get("warning")), "alarm": _clean(src.get("alarm")),
        "warningHi": _clean(src.get("warningHi")), "alarmHi": _clean(src.get("alarmHi")),
        "direction": src.get("alarmDirection", "high"),
    }
```
`sensor_profiles.py`: w `DEFAULT_SENSOR_PROFILES` dla `tire_pressure_{fl,fr,rl,rr}` dodać `"warningHi": 2.4, "alarmHi": 2.6` (jeśli tych wpisów nie ma w defaults — dodać cztery wpisy `min 1.4, warning 1.8, alarm 1.6, max 2.8, alarmDirection "low", unit "bar", displayName "Tire Pressure FL"…`, `sensorIndex` kolejne wolne). W `load_sensor_profiles()` po scaleniu brakujących czujników dodać scalanie brakujących **pól** w istniejących wpisach (`for k, d in defaults.items(): for f, v in d.items(): profiles[k].setdefault(f, v)` → `changed = True` gdy coś dodano).

`main.py` `Dashboard`:
```python
    @Slot(str, result="QVariantMap")
    def thresholdFor(self, key: str):
        from backend.thresholds import threshold_for
        from backend.sensor_catalog import obd_gauge_profiles
        return threshold_for(key, self._sensorProfiles, obd_gauge_profiles()) or {}
```

- [ ] **Step 4: run** `./venv/bin/python -m pytest -q && ./venv/bin/python -m py_compile main.py backend/thresholds.py backend/sensor_profiles.py`
- [ ] **Step 5: Commit** — `"unified thresholds: registry + OBD, two-sided TPMS limits"`

---

### Task 5: Statystyki historii w `ChartDataService`

**Files:**
- Modify: `backend/services/chart_service.py` (nowa metoda `stats`), `main.py` (slot `channelStats`)
- Create: `tests/test_chart_stats.py`

**Interfaces:**
- Produces: `ChartDataService.stats(key: str, window_secs: float) -> dict | None`:
  `{"first","last","min","max","n","span_secs","slope_per_min"}`; `None` gdy brak klucza lub `n < 2`; `slope_per_min = projection.slope_per_min(samples)` (Task 6 dostarcza; tu wstępnie lokalna regresja — patrz krok 3).
- `Dashboard.channelStats(key, window_secs) -> QVariantMap` (pusty gdy None).

- [ ] **Step 1: failing tests**

```python
import time
from backend.services.telemetry_bus import TelemetryBus
from backend.services.chart_service import ChartDataService

def _svc_with(samples):  # samples: [(t_offset_secs, value)]
    bus = TelemetryBus(); svc = ChartDataService(bus)
    now = time.time()
    with svc._lock:
        from collections import deque
        svc._buffers["k"] = deque([(now - 1200 + t, v) for t, v in samples], maxlen=100)
    return svc

def test_stats_basic():
    s = _svc_with([(0, 90.0), (300, 92.0), (600, 96.0), (900, 100.0), (1200, 104.0)]).stats("k", 1200)
    assert s["first"] == 90.0 and s["last"] == 104.0 and s["min"] == 90.0 and s["max"] == 104.0 and s["n"] == 5
    assert abs(s["slope_per_min"] - 0.7) < 0.05          # 14 °C / 20 min

def test_stats_window_limits_samples():
    s = _svc_with([(0, 50.0), (900, 90.0), (1000, 92.0), (1200, 94.0)]).stats("k", 360)
    assert s["first"] == 90.0 and s["n"] == 3

def test_stats_none_for_unknown_or_single():
    assert _svc_with([(0, 1.0)]).stats("k", 600) is None
    assert _svc_with([]).stats("zz", 600) is None

def test_flat_series_has_zero_slope():
    s = _svc_with([(i * 60, 92.0) for i in range(21)]).stats("k", 1200)
    assert abs(s["slope_per_min"]) < 1e-9
```

- [ ] **Step 2: run → AttributeError: stats**

- [ ] **Step 3: implement** (w `chart_service.py`)

```python
    def stats(self, key: str, window_secs: float):
        cutoff = time.time() - float(window_secs)
        with self._lock:
            buf = self._buffers.get(key)
            pts = [(t, v) for t, v in buf if t >= cutoff] if buf else []
        if len(pts) < 2:
            return None
        from backend.projection import slope_per_min
        vals = [v for _, v in pts]
        return {"first": pts[0][1], "last": pts[-1][1], "min": min(vals), "max": max(vals),
                "n": len(pts), "span_secs": pts[-1][0] - pts[0][0], "slope_per_min": slope_per_min(pts)}
```
Task 6 tworzy `backend/projection.py`; w tym zadaniu utworzyć go **tylko** z funkcją `slope_per_min(points)` (regresja liniowa metodą najmniejszych kwadratów, wynik w jednostkach/min, `0.0` gdy rozpiętość czasu < 1 s):
```python
def slope_per_min(points):
    if len(points) < 2:
        return 0.0
    t0 = points[0][0]
    xs = [(t - t0) / 60.0 for t, _ in points]; ys = [v for _, v in points]
    if xs[-1] - xs[0] < 1 / 60:
        return 0.0
    n = len(xs); mx = sum(xs) / n; my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    return 0.0 if sxx == 0 else sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
```
`main.py`: `@Slot(str, float, result="QVariantMap") def channelStats(self, key, window_secs): return self._chart_service.stats(key, window_secs) or {}` (nazwa atrybutu serwisu wykresu — sprawdzić w `Dashboard.__init__`, jest wstrzykiwany z `main()` `main.py:2162`).

- [ ] **Step 4: run** `./venv/bin/python -m pytest -q`
- [ ] **Step 5: Commit** — `"chart history stats: first/last/min/max/slope per channel window"`

---

### Task 6: Prognoza i dryf

**Files:**
- Modify: `backend/projection.py` (dodać `eta_minutes`, `drift_significant`, `median_slope`)
- Modify: `backend/services/chart_service.py` (`slope_per_min` w `stats` → mediana z trzech okien)
- Create: `tests/test_projection.py`

**Interfaces:**
- Produces:
  ```python
  def median_slope(points, window_secs) -> float   # mediana slope_per_min dla okien: pełne, /2, /4 (liczone od końca)
  def eta_minutes(last, slope_per_min, threshold, direction, span_range) -> float | None
  def drift_significant(first, last, span_range) -> bool   # |last-first| >= 0.04*span_range
  ```
  `direction`: `"high"` (próg powyżej) lub `"low"`. Zwraca `None`, gdy `threshold is None`, gdy nachylenie nie prowadzi ku progowi, gdy `|slope| < 0.02*span_range` na minutę, lub gdy wynik > 600 min.

- [ ] **Step 1: failing tests**

```python
from backend.projection import eta_minutes, drift_significant, median_slope

def test_eta_rising_to_high_threshold():
    assert abs(eta_minutes(104, 1.3, 108, "high", 60) - 3.08) < 0.05

def test_eta_none_when_moving_away():
    assert eta_minutes(104, -1.3, 108, "high", 60) is None

def test_eta_none_when_slope_too_small():
    assert eta_minutes(104, 0.5, 108, "high", 60) is None   # 0.02*60 = 1.2/min minimum

def test_eta_low_direction():
    assert abs(eta_minutes(1.9, -0.05, 1.8, "low", 1.4) - 2.0) < 0.01

def test_eta_none_when_past_threshold_or_missing():
    assert eta_minutes(110, 2.0, 108, "high", 60) is None
    assert eta_minutes(110, 2.0, None, "high", 60) is None

def test_drift_significant_threshold():
    assert drift_significant(92, 94.5, 60) is True
    assert drift_significant(92, 93, 60) is False

def test_median_slope_damps_single_spike():
    import time
    now = time.time()
    pts = [(now - 1200 + i * 60, 92.0) for i in range(20)] + [(now, 99.0)]
    assert median_slope(pts, 1200) < 0.2
```

- [ ] **Step 2: run → ImportError**

- [ ] **Step 3: implement**

```python
import statistics

def median_slope(points, window_secs):
    if len(points) < 2:
        return 0.0
    t_end = points[-1][0]
    slopes = []
    for div in (1, 2, 4):
        cut = t_end - window_secs / div
        sub = [p for p in points if p[0] >= cut]
        if len(sub) >= 4:
            slopes.append(slope_per_min(sub))
    return statistics.median(slopes) if slopes else slope_per_min(points)

def eta_minutes(last, slope, threshold, direction, span_range):
    if threshold is None or slope is None or span_range <= 0:
        return None
    if abs(slope) < 0.02 * span_range:
        return None
    dist = (threshold - last) if direction == "high" else (last - threshold)
    if dist <= 0:
        return None
    toward = slope > 0 if direction == "high" else slope < 0
    if not toward:
        return None
    eta = dist / abs(slope)
    return eta if eta <= 600 else None

def drift_significant(first, last, span_range):
    return span_range > 0 and abs(last - first) >= 0.04 * span_range
```
W `chart_service.stats`: `"slope_per_min": median_slope(pts, window_secs)` zamiast `slope_per_min(pts)` (test `test_stats_basic` z Task 5 nadal przechodzi — dane liniowe).

- [ ] **Step 4: run** `./venv/bin/python -m pytest -q`
- [ ] **Step 5: Commit** — `"projection: damped slope, time-to-threshold, drift significance"`

---

### Task 7: Werdykt

**Files:**
- Create: `backend/verdict.py`, `tests/test_verdict.py`
- Modify: `main.py` (`Dashboard`: właściwości `verdictLevel`, `verdictText`, sygnał `verdictChanged`, obliczanie co 500 ms w `update_data`)

**Interfaces:**
- Produces:
  ```python
  # channels: list[dict] = [{"key","label","unit","value","fresh":bool,"threshold":dict|None,"stats":dict|None}]
  # takeover: dict|None = {"text","state": "pending"|"acked"|"done"|None, "acked_ago_secs": float|None}
  def compute_verdict(channels, takeover) -> dict  # {"level": "calm|watch|alarm|call", "text": str, "key": str|None}
  def channel_state(value, thr) -> str             # "calm"|"warn"|"alarm"; obsługuje direction i *Hi
  def format_value(value, unit) -> str             # "104 °C", "0.99 λ", "+22 %", "1.71 bar" (1 miejsce gdy |v|<10, 2 dla bar)
  ```
- Consumes: Task 4 `threshold_for`, Task 5 `stats`, Task 6 `drift_significant`.

- [ ] **Step 1: failing tests**

```python
from backend.verdict import compute_verdict, channel_state, format_value

THR = {"min": 60, "max": 120, "warning": 102, "alarm": 111, "warningHi": None, "alarmHi": None, "direction": "high", "unit": "°C", "label": "Temperatura cieczy"}
LOW = {"min": 1.4, "max": 2.8, "warning": 1.8, "alarm": 1.6, "warningHi": 2.4, "alarmHi": 2.6, "direction": "low", "unit": "bar", "label": "Tył P"}

def ch(key, value, thr, first=None, fresh=True, label=None):
    return {"key": key, "label": label or thr["label"], "unit": thr["unit"], "value": value, "fresh": fresh, "threshold": thr,
            "stats": None if first is None else {"first": first, "last": value, "min": min(first, value), "max": max(first, value), "n": 10, "slope_per_min": 0.0}}

def test_channel_state_high_and_two_sided():
    assert channel_state(92, THR) == "calm" and channel_state(104, THR) == "warn" and channel_state(112, THR) == "alarm"
    assert channel_state(1.71, LOW) == "warn" and channel_state(1.5, LOW) == "alarm"
    assert channel_state(2.5, LOW) == "warn" and channel_state(2.7, LOW) == "alarm"

def test_calm_text():
    assert compute_verdict([ch("c", 92, THR)], None) == {"level": "calm", "text": "Wszystko w normie", "key": None}

def test_watch_names_channel_with_delta():
    v = compute_verdict([ch("c", 104, THR, first=92)], None)
    assert v["level"] == "watch" and v["key"] == "c"
    assert v["text"] == "Temperatura cieczy rośnie — 104 °C, +12 w 20 min"

def test_alarm_beats_watch():
    v = compute_verdict([ch("c", 104, THR, first=92), ch("t", 1.5, LOW)], None)
    assert v["level"] == "alarm" and v["text"] == "Tył P 1.50 bar — alarm"

def test_pit_pending_is_watch_when_channels_calm():
    v = compute_verdict([ch("c", 92, THR)], {"text": "Box za 2", "state": "pending", "acked_ago_secs": None})
    assert v == {"level": "watch", "text": "Polecenie z boksu czeka na wykonanie", "key": None}

def test_call_for_two_seconds_after_ack():
    v = compute_verdict([ch("c", 92, THR)], {"text": "Box za 2 okrążenia", "state": "acked", "acked_ago_secs": 1.0})
    assert v["level"] == "call" and v["text"] == "Boks potwierdził — Box za 2 okrążenia"
    v2 = compute_verdict([ch("c", 92, THR)], {"text": "Box za 2 okrążenia", "state": "acked", "acked_ago_secs": 3.0})
    assert v2["level"] == "watch"   # acked but not done → still pending execution

def test_text_is_capped_at_60():
    long = dict(THR, label="Bardzo długa nazwa kanału która nie zmieści się w pasie werdyktu")
    assert len(compute_verdict([ch("c", 104, long, first=92)], None)["text"]) <= 60

def test_stale_channel_with_threshold_is_ignored_not_alarm():
    assert compute_verdict([ch("c", 130, THR, fresh=False)], None)["level"] == "calm"

def test_format_value():
    assert format_value(104, "°C") == "104 °C" and format_value(0.987, "λ") == "0.99 λ"
    assert format_value(1.71, "bar") == "1.71 bar" and format_value(22, "%") == "+22 %"
```

- [ ] **Step 2: run → ImportError**

- [ ] **Step 3: implement `backend/verdict.py`**

```python
CALM = "Wszystko w normie"
PIT_PENDING = "Polecenie z boksu czeka na wykonanie"
MAX_LEN = 60

def channel_state(value, thr):
    if thr is None or value is None:
        return "calm"
    d = thr.get("direction", "high")
    w, a, wh, ah = thr.get("warning"), thr.get("alarm"), thr.get("warningHi"), thr.get("alarmHi")
    if d == "low":
        if a is not None and value <= a: return "alarm"
        if ah is not None and value >= ah: return "alarm"
        if w is not None and value <= w: return "warn"
        if wh is not None and value >= wh: return "warn"
    else:
        if a is not None and value >= a: return "alarm"
        if w is not None and value >= w: return "warn"
    return "calm"

def format_value(value, unit):
    if unit == "bar":
        s = f"{value:.2f}"
    elif unit == "%":
        s = f"{value:+.0f}"
    elif abs(value) < 10:
        s = f"{value:.2f}" if unit == "λ" else f"{value:.1f}"
    else:
        s = f"{value:.0f}"
    return f"{s} {unit}".strip()

def _cap(text):
    return text if len(text) <= MAX_LEN else text[:MAX_LEN - 1] + "…"

def _severity(ch):
    thr = ch["threshold"]; v = ch["value"]
    rng = (thr.get("max") or 0) - (thr.get("min") or 0) or 1.0
    ref = thr.get("alarm") if channel_state(v, thr) == "alarm" else thr.get("warning")
    return abs(v - ref) / rng if ref is not None else 0.0

def _watch_text(ch):
    st = ch.get("stats")
    if st and st.get("first") is not None:
        delta = ch["value"] - st["first"]
        verb = "rośnie" if delta > 0 else "spada" if delta < 0 else "poza zakresem"
        d = f"{delta:+.0f}" if abs(delta) >= 10 else f"{delta:+.1f}"
        return f"{ch['label']} {verb} — {format_value(ch['value'], ch['unit'])}, {d} w 20 min"
    return f"{ch['label']} poza zakresem — {format_value(ch['value'], ch['unit'])}"

def compute_verdict(channels, takeover):
    live = [c for c in channels if c.get("fresh") and c.get("threshold") and c.get("value") is not None]
    alarms = [c for c in live if channel_state(c["value"], c["threshold"]) == "alarm"]
    warns = [c for c in live if channel_state(c["value"], c["threshold"]) == "warn"]
    if alarms:
        c = max(alarms, key=_severity)
        return {"level": "alarm", "text": _cap(f"{c['label']} {format_value(c['value'], c['unit'])} — alarm"), "key": c["key"]}
    if takeover and takeover.get("state") == "acked" and (takeover.get("acked_ago_secs") or 99) <= 2.0:
        return {"level": "call", "text": _cap(f"Boks potwierdził — {takeover.get('text', '')}"), "key": None}
    if warns:
        c = max(warns, key=_severity)
        return {"level": "watch", "text": _cap(_watch_text(c)), "key": c["key"]}
    if takeover and takeover.get("state") in ("pending", "acked"):
        return {"level": "watch", "text": PIT_PENDING, "key": None}
    return {"level": "calm", "text": CALM, "key": None}
```

W `main.py` `Dashboard`: pola `self._verdict = {"level": "calm", "text": CALM, "key": None}`, `self._verdict_last_ts = 0.0`; sygnał `verdictChanged = Signal()`; właściwości `verdictLevel`, `verdictText`, `verdictKey` (`notify=verdictChanged`). W `update_data()` na końcu: jeśli `time.time() - self._verdict_last_ts >= 0.5` → `self._recompute_verdict()`:
```python
    def _recompute_verdict(self):
        from backend.verdict import compute_verdict
        from backend.thresholds import threshold_for
        from backend.sensor_catalog import obd_gauge_profiles
        values = self._state_store.get_sensor_values(); stamps = self._state_store.get_sensor_timestamps(); now = time.time()
        obd = obd_gauge_profiles(); channels = []
        for key in set(self._sensorProfiles) | {p["key"] for p in obd}:
            thr = threshold_for(key, self._sensorProfiles, obd)
            if not thr or (thr["warning"] is None and thr["alarm"] is None and thr["warningHi"] is None):
                continue
            fresh = key in values and now - stamps.get(key, 0.0) <= _sensor_stale_after(key)
            st = self._chart_service.stats(key, 1200) if fresh else None
            channels.append({"key": key, "label": thr["label"], "unit": thr["unit"], "value": values.get(key), "fresh": fresh, "threshold": thr, "stats": st})
        v = compute_verdict(channels, self._takeover_summary())   # Task 8 dostarcza; do tego czasu metoda zwraca None
        self._verdict_last_ts = now
        if v != self._verdict:
            self._verdict = v; self.verdictChanged.emit(); self._schedule_display_publish()
```
Dodać w tym zadaniu `def _takeover_summary(self): return None` (Task 8 nadpisze).

- [ ] **Step 4: run** `./venv/bin/python -m pytest -q && ./venv/bin/python -m py_compile main.py backend/verdict.py`
- [ ] **Step 5: Commit** — `"verdict engine: one sentence for the top strip, recomputed every 500 ms"`

---

### Task 8: Skrzynka wiadomości i stan przejęcia

**Files:**
- Create: `backend/inbox.py`, `tests/test_inbox.py`
- Modify: `main.py` (`Dashboard`: `inbox` property, `inboxChanged`, `inbox_mark_done(id)`, hook w `check_warnings` na nową flagę, `acknowledge_flag`, `send_driver_message`, `_takeover_summary`, `takeoverState`), `main.py` `_on_race_cmd` (`race_clear` czyści skrzynkę)

**Interfaces:**
- Produces:
  ```python
  class Inbox:
      def __init__(self, path="inbox.json", max_items=50)
      def add_incoming(self, id, kind, text, ts=None) -> dict   # kind: "info"|"pit"|"flag"; ignoruje duplikat id
      def add_outgoing(self, text, ts=None) -> dict
      def ack(self, id, ts=None) -> bool
      def mark_done(self, id) -> bool
      def clear(self) -> None
      def items(self) -> list[dict]     # nowsze pierwsze; wpis: {id, ts, kind, text, acked, ackedTs, done, outgoing}
      def pending(self) -> dict | None  # najnowszy incoming z kind in (info, pit) i done=False
  ```
  `Dashboard.inbox -> QVariantList`, `Dashboard.inbox_mark_done(str)`, `Dashboard.takeoverState -> QVariantMap` `{id, kind, text, state}` (`state`: `pending` gdy flaga aktywna i nie ack; `acked` po ack (do wygaśnięcia); `none`), `_takeover_summary()` dla werdyktu (`{"text","state","acked_ago_secs"}` gdzie `state` = `"pending"` gdy `Inbox.pending()` istnieje i nie acked, `"acked"` gdy acked i nie done, `None` gdy brak).

- [ ] **Step 1: failing tests**

```python
import json
from backend.inbox import Inbox

def test_add_ack_done_roundtrip(tmp_repo):
    ib = Inbox()
    e = ib.add_incoming("f1", "pit", "Box za 2 okrążenia", ts=100.0)
    assert e["acked"] is False and ib.pending()["id"] == "f1"
    assert ib.ack("f1", ts=101.0) and ib.items()[0]["ackedTs"] == 101.0
    assert ib.pending()["id"] == "f1"          # acked ≠ wykonane
    assert ib.mark_done("f1") and ib.pending() is None

def test_persisted_and_reloaded(tmp_repo):
    Inbox().add_incoming("a", "info", "Żółta w sektorze 2")
    assert Inbox().items()[0]["text"] == "Żółta w sektorze 2"
    assert json.loads((tmp_repo / "inbox.json").read_text())[0]["id"] == "a"

def test_duplicate_id_ignored_and_order_newest_first(tmp_repo):
    ib = Inbox()
    ib.add_incoming("a", "info", "1", ts=1); ib.add_incoming("b", "info", "2", ts=2); ib.add_incoming("a", "info", "dup", ts=3)
    assert [i["id"] for i in ib.items()] == ["b", "a"] and len(ib.items()) == 2

def test_max_items(tmp_repo):
    ib = Inbox(max_items=3)
    for i in range(5): ib.add_incoming(str(i), "info", str(i), ts=i)
    assert [i["id"] for i in ib.items()] == ["4", "3", "2"]

def test_outgoing_and_race_flags_do_not_become_pending(tmp_repo):
    ib = Inbox(); ib.add_outgoing("przednie koła ślizgają"); ib.add_incoming("r", "flag", "RED FLAG")
    assert ib.pending() is None and ib.items()[0]["outgoing"] is True

def test_clear(tmp_repo):
    ib = Inbox(); ib.add_incoming("a", "info", "x"); ib.clear(); assert ib.items() == [] and Inbox().items() == []
```

- [ ] **Step 2: run → ImportError**

- [ ] **Step 3: implement `backend/inbox.py`** (lista w pamięci + atomowy zapis JSON po każdej zmianie; `uuid4().hex` dla wychodzących), oraz wpięcia w `main.py`:
  - `Dashboard.__init__`: `self._inbox = Inbox()`; `inboxChanged = Signal()`; `@Property("QVariantList", notify=inboxChanged) inbox`.
  - W `check_warnings()` w miejscu diffu `_activeFlagOverlay` (`main.py:382-386`): gdy nowy `flag["id"]` ≠ poprzedni i `flag` niepusty → `kind = "pit" if flag["flag_type"] == "pit" else "info" if flag["flag_type"] == "info" else "flag"`; `text = flag.get("message") or headline` (dla flag wyścigowych `f"{flag_type.upper()} FLAG"`); `self._inbox.add_incoming(flag["id"], kind, text)`; `inboxChanged.emit()`; `_schedule_display_publish()`.
  - `acknowledge_flag(id)`: dodatkowo `self._inbox.ack(id)`; zapamiętać `self._last_ack_ts = time.time()`; emit `inboxChanged`.
  - `send_driver_message(text)`: `self._inbox.add_outgoing(text)`; emit.
  - `@Slot(str) inbox_mark_done(self, id)` → `mark_done` + emit + publish.
  - `takeoverState` property: z `_activeFlagOverlay` (`{"id","kind","text","state": "pending"|"acked"}`) lub `{"state": "none"}`; `_takeover_summary()`: `p = self._inbox.pending()`; brak → `None`; inaczej `{"text": p["text"], "state": "acked" if p["acked"] else "pending", "acked_ago_secs": (now - p["ackedTs"]) if p["ackedTs"] else None}`.
  - `AdminBackend._on_race_cmd` przy `race_clear`: wywołać `dashboard.clear_inbox()` (Dashboard dostaje `@Slot() clear_inbox`); powiązanie przez referencję, którą `AdminBackend` już ma do szyny — jeśli nie ma referencji do `Dashboard`, opublikować `event/inbox_clear` na szynie i zasubskrybować w `Dashboard` (wzorzec `_on_save_layout`).

- [ ] **Step 4: run** `./venv/bin/python -m pytest -q && ./venv/bin/python -m py_compile main.py backend/inbox.py`
- [ ] **Step 5: Commit** — `"inbox: persisted pit-wall message log with ack/done; takeover state for the UI"`

---

### Task 9: Nowe komendy MQTT i ustawienia auta

**Files:**
- Modify: `backend/services/mqtt_service.py:310-457` (`_handle_command`), `main.py` (`AdminBackend`: `tireTargets`, `fuelPerLapPct`, `pitTargetSecs`, `lapsToFlag`, `fuelLapsLeft`, `avgLapSecs`; `Dashboard`: `currentView`, `nightMode`, `set_view`, `set_night`, subskrypcje szyny)
- Create: `backend/ui_settings.py`, `tests/test_ui_settings.py`, `tests/test_command_routing.py`, `backend/commands.py`

**Interfaces:**
- Produces: `backend/commands.py`:
  ```python
  VIEWS = ("overview", "pit", "stint", "stop", "diag")
  def route_extra_command(ctype: str, body) -> tuple[str, dict] | None
  # "tire_targets" {fl,fr,rl,rr} -> ("event/tire_targets", {"fl":2.1,...})  (floaty; brakujące pomijane)
  # "fuel_per_lap" 1.3           -> ("event/fuel_per_lap", {"pct": 1.3})
  # "pit_target" 80              -> ("event/pit_target", {"seconds": 80.0})
  # "view" "stint"               -> ("event/set_view", {"view": "stint"})   (nieznany widok -> None)
  # "night" 1|true|"1"|"on"      -> ("event/night", {"night": True})
  ```
  `ui_settings.load_ui_settings() -> {"night": bool}`, `save_ui_settings(dict)`.
  `AdminBackend`: `tireTargets` (`QVariantMap` `{fl,fr,rl,rr}` domyślnie 2.1), `fuelPerLapPct` (float, domyślnie 0 = nieznane), `pitTargetSecs` (float, domyślnie 80), `lapsToFlag` (float: `raceRemaining / avgLapSecs` gdy `avgLapSecs > 0`, inaczej 0), `fuelLapsLeft` (float: `dashboard.fuelMain / fuelPerLapPct` gdy `fuelPerLapPct > 0`, inaczej 0) — `AdminBackend` dostaje referencję do `fuelMain` przez callback `fuel_provider` przekazany w konstruktorze; persist w `race_config.json` (`tire_targets`, `fuel_per_lap_pct`, `pit_target_secs`).
  `Dashboard.currentView` (str, notify `viewChanged`), `@Slot(str) set_view`, `nightMode` (bool, notify `nightChanged`), `@Slot(bool) set_night` (zapis `ui_settings.json`).

- [ ] **Step 1: failing tests**

`tests/test_command_routing.py`:
```python
from backend.commands import route_extra_command as r

def test_tire_targets(): assert r("tire_targets", {"fl": "2.1", "fr": 2.15, "rl": 2.0}) == ("event/tire_targets", {"fl": 2.1, "fr": 2.15, "rl": 2.0})
def test_fuel_per_lap(): assert r("fuel_per_lap", "1.3") == ("event/fuel_per_lap", {"pct": 1.3})
def test_pit_target(): assert r("pit_target", 80) == ("event/pit_target", {"seconds": 80.0})
def test_view_known_and_unknown():
    assert r("view", "stint") == ("event/set_view", {"view": "stint"}); assert r("view", "nope") is None
def test_night_variants():
    for b in (1, True, "1", "on", "true"): assert r("night", b) == ("event/night", {"night": True})
    assert r("night", "0") == ("event/night", {"night": False})
def test_unknown_type(): assert r("dance", "x") is None
```
`tests/test_ui_settings.py`:
```python
def test_defaults_and_roundtrip(tmp_repo):
    from backend.ui_settings import load_ui_settings, save_ui_settings
    assert load_ui_settings() == {"night": False}
    save_ui_settings({"night": True}); assert load_ui_settings()["night"] is True
```

- [ ] **Step 2: run → ImportError**

- [ ] **Step 3: implement** `backend/commands.py` i `backend/ui_settings.py` (atomowy zapis). W `mqtt_service._handle_command` przed gałęzią `else:` dodać:
```python
        else:
            routed = route_extra_command(ctype, body)
            if routed:
                self._bus.publish(*routed)
            else:
                print("[mqtt] unhandled command type:", ctype)
```
(zachowując ack dla `id`). `Dashboard.__init__` subskrybuje `event/set_view` i `event/night` (marszalizacja `QMetaObject.invokeMethod` jak `_on_save_layout`); `AdminBackend` subskrybuje `event/tire_targets`, `event/fuel_per_lap`, `event/pit_target` i zapisuje do `race_config.json` przez istniejący `_save_race_config`. `lapsToFlag`: `avgLapSecs` = średnia z `dashboard.gpsLapTimes` (ostatnie 5) jeśli są, inaczej `targetLapTime`, inaczej 0. Każda zmiana → `adminStateChanged` / `_schedule_display_publish` (Dashboard).

- [ ] **Step 4: run** `./venv/bin/python -m pytest -q && ./venv/bin/python -m py_compile main.py backend/services/mqtt_service.py backend/commands.py backend/ui_settings.py`
- [ ] **Step 5: Commit** — `"MQTT: tire_targets, fuel_per_lap, pit_target, view, night commands; car-side settings"`

---

### Task 10: `display_state` i wiersze diagnostyki

**Files:**
- Create: `backend/display_state.py`, `backend/diag.py`, `tests/test_display_state.py`, `tests/test_diag.py`
- Modify: `main.py:725-779` (`_build_display_state` deleguje do `build_display_state`), `main.py` (`diagRows` property + `QTimer` 2000 ms), `backend/services/mqtt_service.py` (`outbox_depth()`)

**Interfaces:**
- Produces:
  ```python
  def build_display_state(*, driver, config_index, config_name, level, selected_section, seq, ts, gauge_menu, ui,
                          slots, available_profiles, available_configs, view, verdict, takeover, night,
                          module_registry, cycle_order) -> dict
  # stare klucze identycznie jak dziś (panels/panelNames/panelSensors wyliczane ze slots), plus:
  # "mode":"console","view","verdict":{"level","text"},"takeover":{...}|None,"night","cycleOrder","moduleRegistry"
  def diag_rows(*, values, stamps, now, catalog, gps_enabled, network_name, signal_strength,
                server_connected, outbox_depth, tpms_stale_secs=600.0) -> list[dict]
  # [{"name","state":"ok|off|bad","detail"}] w kolejności: OBD/CAN, poll diagnostyczny, moduł przedni, moduł tylny, TPMS, GPS, modem/Wi-Fi, łącze z boksem
  ```
  `MqttTelemetryService.outbox_depth() -> int` (liczba wierszy w outboxie; 0 gdy brak). `Dashboard.diagRows` (`QVariantList`, notify `diagChanged`, odświeżane co 2 s).

- [ ] **Step 1: failing tests**

`tests/test_display_state.py`:
```python
from backend.display_state import build_display_state
from backend.modules import registry_for_qml, CYCLE_ORDER

SLOTS = [{"module": 1, "config": {"sensorKey": "obd_coolant_temp", "style": 2}},
         {"module": 7, "config": {}},
         {"module": 3, "config": {"sensorKeyA": "obd_rpm", "sensorKeyB": None}}]

def _ds(**kw):
    base = dict(driver="Milosz", config_index=0, config_name="Default", level=1, selected_section=-1, seq=5, ts=1.0,
                gauge_menu=[False]*3, ui={}, slots=SLOTS, available_profiles=["Milosz"], available_configs=["Default"],
                view="overview", verdict={"level": "calm", "text": "Wszystko w normie", "key": None}, takeover=None,
                night=False, module_registry=registry_for_qml(), cycle_order=CYCLE_ORDER)
    base.update(kw); return build_display_state(**base)

def test_legacy_keys_present_and_panels_length_3():
    d = _ds()
    for k in ("driver","configIndex","configName","level","selectedSection","seq","ts","gaugeMenu","ui","panels","panelNames","panelSensors","slots","availableProfiles","availableConfigs"):
        assert k in d
    assert d["panels"] == [1, 7, 3] and d["panelNames"] == ["nadzor", "wyscig", "dwa"]
    assert d["panelSensors"] == ["obd_coolant_temp", None, ["obd_rpm", None]]

def test_new_keys():
    d = _ds(takeover={"id": "f1", "kind": "pit", "text": "Box", "state": "pending"})
    assert d["mode"] == "console" and d["view"] == "overview" and d["night"] is False
    assert d["verdict"]["text"] == "Wszystko w normie" and d["takeover"]["state"] == "pending"
    assert d["cycleOrder"] == [1,2,3,4,5,6,7] and d["moduleRegistry"][1]["name"] == "jeden"
    assert d["slots"][0]["config"]["style"] == 2 and d["slots"][0]["moduleName"] == "nadzor"

def test_empty_slots_give_empty_panels():
    d = _ds(slots=[]); assert d["panels"] == [] and d["slots"] == []
```
`tests/test_diag.py`:
```python
from backend.diag import diag_rows
CAT = [{"key": "obd_rpm", "source": "obd", "status": "live"}, {"key": "obd_short_fuel_trim", "source": "obd", "status": "live"},
       {"key": "tire_pressure_fl", "source": "tpms", "status": "planned"}, {"key": "bay_temp", "source": "front", "status": "planned"},
       {"key": "diff_temp", "source": "rear", "status": "planned"}]

def rows(**kw):
    base = dict(values={"obd_rpm": 1.0, "obd_short_fuel_trim": 2.0}, stamps={"obd_rpm": 99.8, "obd_short_fuel_trim": 96.0}, now=100.0,
                catalog=CAT, gps_enabled=False, network_name="Orange", signal_strength=3, server_connected=True, outbox_depth=0)
    base.update(kw); return {r["name"]: r for r in diag_rows(**base)}

def test_obd_ok_with_count_and_age():
    r = rows()["OBD / CAN silnika"]; assert r["state"] == "ok" and r["detail"] == "2 kanały · 0.2 s temu"

def test_poll_row_uses_trim_age(): assert rows()["Poll diagnostyczny"]["detail"] == "co 12 s · 4 s temu"
def test_planned_nodes_off(): assert rows()["Moduł przedni"]["state"] == "off" and rows()["Moduł przedni"]["detail"] == "brak węzła CAN"
def test_tpms_never_seen_is_off(): assert rows()["TPMS 433 MHz"] == {"name": "TPMS 433 MHz", "state": "off", "detail": "brak czujnika"}
def test_tpms_stale_is_bad():
    r = rows(values={"tire_pressure_fl": 2.0, "obd_rpm": 1.0}, stamps={"tire_pressure_fl": 100 - 6*60, "obd_rpm": 99.9})["TPMS 433 MHz"]
    assert r["state"] == "bad" and r["detail"] == "brak ramki od 6 min"
def test_gps_disabled(): assert rows()["GPS"]["detail"] == "wyłączony w konfiguracji" and rows()["GPS"]["state"] == "off"
def test_network_and_link():
    assert rows()["Modem / Wi-Fi"]["detail"] == "Orange · 3 kreski"
    assert rows()["Łącze z boksem"]["detail"] == "outbox pusty" and rows(server_connected=False)["Łącze z boksem"]["state"] == "bad"
    assert rows(outbox_depth=12)["Łącze z boksem"]["detail"] == "outbox 12"
```

- [ ] **Step 2: run → ImportError**
- [ ] **Step 3: implement** obie funkcje; `_build_display_state` w `main.py` zbiera argumenty (jak dziś) i wywołuje `build_display_state(...)` — logika `panels/panelNames/panelSensors/slots` (`main.py:729-763`) przenosi się do `backend/display_state.py` bez zmian semantycznych poza `moduleName` z rejestru. `diagRows`: `QTimer` 2000 ms w `Dashboard.__init__` → `_refresh_diag()` woła `diag_rows(...)` z `self._state_store`, `sensor_catalog.CATALOG`, `config.GPS_ENABLED`, `self.networkName`, `self.signalStrength`, `self.serverConnected`, `self._mqtt.outbox_depth()` (jeśli `Dashboard` nie ma referencji do serwisu MQTT — dodać ją w `main()` przez `dashboard.set_mqtt_service(svc)`; `outbox_depth()` wykonuje `SELECT COUNT(*)` na tabeli outboxu przez istniejące połączenie sqlite, z blokadą; przy braku outboxu zwraca 0).
- [ ] **Step 4: run** `./venv/bin/python -m pytest -q && ./venv/bin/python -m py_compile main.py backend/display_state.py backend/diag.py backend/services/mqtt_service.py && ./venv/bin/python -c "import main"`
- [ ] **Step 5: Commit** — `"display_state: console fields (view, verdict, takeover, night, registry) + diag rows"`

---

### Task 11: Fałszywy backend i harness renderu QML

**Files:**
- Create: `tools/__init__.py`, `tools/fake_backend.py`, `tools/render_console.py`, `docs/design/scenarios/calm.json`, `docs/design/scenarios/drift.json`, `tests/test_fake_backend_contract.py`, `.gitignore` (dodać `docs/design/renders/`)

**Interfaces:**
- Produces:
  ```python
  # tools/fake_backend.py
  DASHBOARD_API = {  # nazwa -> "prop" | "slot" | "signal"  — pełna lista tego, co QML konsoli może wołać na `dashboard`
    "dashboardLevel": "prop", "selectedSection": "prop", "sectionModuleIds": "prop", "moduleRegistry": "prop", "cycleOrder": "prop",
    "slotConfigs": "prop", "sensorList": "prop", "activeWarnings": "prop", "hasAlarms": "prop", "isWarningActive": "prop",
    "hasFlagOverlay": "prop", "activeFlagOverlay": "prop", "serverConnected": "prop", "signalStrength": "prop", "networkName": "prop",
    "activeProfileName": "prop", "gaugeMenuActive": "prop", "verdictLevel": "prop", "verdictText": "prop", "verdictKey": "prop",
    "currentView": "prop", "nightMode": "prop", "inbox": "prop", "takeoverState": "prop", "diagRows": "prop", "fuelMain": "prop",
    "lapCount": "prop", "lastLapTime": "prop", "bestLapTime": "prop", "gpsLapTimes": "prop",
    "getSensorValues": "slot", "getSensorAvailable": "slot", "sensorValuesByKey": "slot", "obdGaugeProfiles": "slot",
    "thresholdFor": "slot", "channelStats": "slot", "getChartDataWindowed": "slot", "report_ui": "slot", "layout_changed": "slot",
    "acknowledge_flag": "slot", "acknowledge_warning": "slot", "inbox_mark_done": "slot", "set_view": "slot", "set_night": "slot",
    "open_settings_menu": "slot", "close_settings_menu": "slot", "send_driver_message": "slot",
    "buttonPressed": "signal", "sensorValuesChanged": "signal", "selectionChanged": "signal", "slotConfigsChanged": "signal",
    "warningStatusChanged": "signal", "flagOverlayChanged": "signal", "verdictChanged": "signal", "viewChanged": "signal",
    "inboxChanged": "signal", "nightChanged": "signal", "diagChanged": "signal", "sensorListChanged": "signal", "lapTimingChanged": "signal",
  }
  ADMIN_API = {"raceRemaining","raceCountdownStarted","targetLapTime","bestLapTime","positionInClass","lastPositionUpdateTs","now",
               "positionDecayDuration","gapAhead","stintStarted","stintElapsedWall","tireTargets","fuelPerLapPct","pitTargetSecs",
               "lapsToFlag","fuelLapsLeft"}  # props; sygnał "adminStateChanged"
  class FakeDashboard(QObject): ...   # każdy prop z DASHBOARD_API jako Property z setterem, sloty zapisują wywołania do self.calls
  class FakeAdmin(QObject): ...
  def load_scenario(path) -> tuple[FakeDashboard, FakeAdmin]
  ```
  `tools/render_console.py QML_FILE SCENARIO_JSON OUT_PNG [--size 1280x400] [--set prop=value ...]`: rejestruje fonty, tworzy `QQuickView`, ustawia context properties `dashboard`/`admin`, ładuje QML, po 400 ms `grabWindow().save(OUT_PNG)`; kod wyjścia 1 przy błędach QML (wypisuje `component.errors()`).
- Kontrakt: `tests/test_fake_backend_contract.py` sprawdza, że **każda** nazwa z `DASHBOARD_API` istnieje na prawdziwej klasie `main.Dashboard` (`hasattr` na klasie — Property/Slot/Signal są atrybutami klasy), analogicznie `ADMIN_API` na `main.AdminBackend`; oraz że skanując `car/console/**/*.qml` (jeśli katalog istnieje) każde `dashboard.<name>` i `admin.<name>` jest w odpowiedniej mapie.

- [ ] **Step 1: failing tests**

```python
import re, pathlib
import main
from tools.fake_backend import DASHBOARD_API, ADMIN_API, FakeDashboard, FakeAdmin, load_scenario

def test_every_fake_name_exists_on_real_dashboard():
    missing = [n for n in DASHBOARD_API if not hasattr(main.Dashboard, n)]
    assert missing == []

def test_every_fake_name_exists_on_real_admin():
    assert [n for n in ADMIN_API if not hasattr(main.AdminBackend, n)] == []

def test_console_qml_only_uses_declared_api():
    root = pathlib.Path("car/console")
    used_d, used_a = set(), set()
    for f in root.rglob("*.qml") if root.exists() else []:
        t = f.read_text()
        used_d |= set(re.findall(r"\bdashboard\.([A-Za-z_]\w*)", t)); used_a |= set(re.findall(r"\badmin\.([A-Za-z_]\w*)", t))
    assert used_d - set(DASHBOARD_API) == set() and used_a - ADMIN_API == set()

def test_fake_dashboard_serves_scenario(qapp):
    d, a = load_scenario("docs/design/scenarios/drift.json")
    assert d.property("verdictLevel") == "watch" and d.sensorValuesByKey()["obd_coolant_temp"] == 104
    assert a.property("raceRemaining") > 0 and d.thresholdFor("obd_coolant_temp")["alarm"] == 111
```

- [ ] **Step 2: run → ImportError**
- [ ] **Step 3: implement** `FakeDashboard` (dynamiczne `Property` per nazwa z `DASHBOARD_API` — utworzyć klasę przez funkcję fabrykującą, która dla każdego `prop` definiuje `Property("QVariant", getter, setter, notify=changed)`; sloty zwracają dane ze scenariusza: `sensorValuesByKey` → `scenario["values"]`, `thresholdFor(key)` → `scenario["thresholds"][key]`, `channelStats(key, w)` → `scenario["stats"].get(key, {})`, `getChartDataWindowed(key, w, n)` → `scenario["series"].get(key, [])`, reszta zapisuje `(name, args)` do `self.calls`). Scenariusze:
  `calm.json` — wartości spokojne (coolant 92, intake 41, lambda 0.99, trims +2/+4, voltage 13.9, MAP 63, MAF 18, tyres 2.06/2.11/1.94/2.02), `verdictLevel: calm`, `verdictText: "Wszystko w normie"`, `currentView: overview`, sloty `[1 s1 coolant, 7, 6]`, admin `raceRemaining 13267, targetLapTime 130.0, bestLapTime 129.812, positionInClass 4, gapAhead 12, stintElapsedWall 2480, tireTargets 2.1×4, fuelPerLapPct 1.31, lapsToFlag 31, fuelLapsLeft 28`.
  `drift.json` — coolant 104, lambda 1.14, trims +9/+22, tyre rr 1.71, `verdictLevel: watch`, `verdictText: "Tył P pod celem — 1.71 bar, −0.35 w 20 min"`, `stats.obd_coolant_temp {first: 92, last: 104, min: 88, max: 104, slope_per_min: 1.3}`, `series.obd_coolant_temp` 60 punktów `[x_off, v]` od 92 do 104, `inbox` z trzema wpisami, `takeoverState {state: none}`.
  `render_console.py` — patrz interfejs; sprawdzić działanie na `car/DashWindow.qml`? Nie — stary QML używa `dashboard.getSensorValues()` itd., które fałszywka też ma; test ręczny: `./venv/bin/python tools/render_console.py car/race_info.qml docs/design/scenarios/calm.json /tmp/x.png --size 425x334` ma wyprodukować PNG bez błędów.

- [ ] **Step 4: run** `./venv/bin/python -m pytest -q && ./venv/bin/python tools/render_console.py car/race_info.qml docs/design/scenarios/calm.json docs/design/renders/legacy_race_info.png --size 425x334 && ls -la docs/design/renders/`
- [ ] **Step 5: Commit** — `"fake backend + offscreen QML render harness with data scenarios"` (renders są ignorowane przez git)

---

## Self-review (wykonane przy pisaniu)

- **Pokrycie spec-u (Plan 1 = §3.4, §3.7, §3.8, §3.10, §3.11 R44–R45, §3.3 R12, §3.9 R39 dane):** R13–R16 → T2, T3, T10; R27 → T4; R28 → T5; R29 → T7; R30 → T6; R32–R34 → T8, T9; R41–R42 → T10; R39 (dane) → T10; R44–R45 → T1, T11; R7 → T1. Poza planem (świadomie): R38 auto-wejście w Zjazd (prędkość) — logika w Planie 2 po stronie QML/`Dashboard` przy widoku; R25 `admin.tireTargets` → T9.
- **Spójność typów:** `migrate_legacy_slot` → `(int, int)` używane w T3; `threshold_for` sygnatura w T4 i T7; `stats` klucze w T5 i T7 (`first/last/min/max/n/slope_per_min`); `route_extra_command` w T9; `build_display_state` argumenty nazwane w T10; `DASHBOARD_API` w T11 wymienia wyłącznie nazwy zdefiniowane w T2–T10 albo istniejące dziś (`getSensorValues`, `report_ui`, `open_settings_menu`, `fuelMain`, `lapCount`, `gpsLapTimes`…).
- **Placeholdery:** brak „TBD”; miejsca „sprawdzić w kodzie” dotyczą nazw atrybutów istniejących obiektów (`self._chart_service`, referencja MQTT), z podanym fallbackiem.
