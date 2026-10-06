# Porządek w backendzie: jeden styl importów, pakiety według odpowiedzialności, zero luźnych plików — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Uporządkować `backend/` tak, żeby każdy moduł był importowany jedną drogą (`backend.<pakiet>.<moduł>`), każdy plik leżał w pakiecie, którego nazwa mówi, co w nim jest, a w samym `backend/` nie było żadnych luźnych `.py` — bez żadnej zmiany zachowania aplikacji.

**Architecture:** Czysty refaktor w trzech etapach, każdy kończy się zielonymi testami i działającą aplikacją. Etap 1 ujednolica importy w miejscu, usuwa trik z `sys.path` i przenosi `config.py` obok `main.py`. Etap 2 wydziela sterowanie kierowcy do `backend/inputs/`. Etap 3 jednym skryptem rozkłada `backend/services/` i luźne pliki do pakietów. Test `tests/test_import_layout.py` pilnuje układu na przyszłość.

**Tech Stack:** Python 3.12, PySide6, pytest. Bez nowych zależności.

**Spec:** brak osobnej specyfikacji — wymagania są w Global Constraints poniżej (ustalone w rozmowie 2026-10-06).

## Global Constraints

- Zero zmian zachowania: żadnej zmiany logiki, nazw klas, sygnatur, tematów busa, formatu plików na dysku.
- Każdy moduł z `backend/` importowany wyłącznie jako `backend.<...>` (w `main.py`, `config.py`, `backend/`, `tools/`, `tests/`). Wyjątek: zapasowy `from secrets_local import` w `config.py`.
- Nikt nie dopisuje katalogu `backend/` do `sys.path` (ani `main.py`, ani `tests/conftest.py`, ani `tools/*.py`).
- W `backend/` nie ma luźnych plików `.py` poza `__init__.py` (i ewentualnym, gitignorowanym `secrets_local.py` na Pi).
- `config.py` leży w korzeniu repo, obok `main.py` — czyta go tylko `main.py`; import `import config` bez zmian.
- Uruchamianie bez zmian: `./venv/bin/python -u main.py` z katalogu repo (tak robi `start-dashboard.sh`), `./venv/bin/python tools/<tool>.py` dla narzędzi.
- Nazwy plików się nie zmieniają, z wyjątkiem modułu sterowania (`input_source.py` → `inputs/__init__.py` + `inputs/base.py`, `keyboard_input.py` → `inputs/keyboard.py`).
- Historyczne plany i specy w `docs/superpowers/` nie są edytowane.
- Testy na macOS: `./venv/bin/python -m pytest -q --deselect tests/test_keyboard_input.py::test_reader_delivers_presses_from_device` — ten jeden test czyta `/proc/self/fd` i działa tylko na Linuksie (na Macu pada już dziś, stan wyjściowy: 384 passed, 1 failed). Na Pi uruchamiaj pełne `pytest -q`.

## Docelowy układ

```
config.py              ustawienia startowe (sprzęt, włączniki, MQTT) — czyta je tylko main.py
main.py
backend/
  __init__.py          (nowy, pusty)
  inputs/              przyciski kierowcy → akcje
    __init__.py          SOURCES, make_inputs (+ reeksport kontraktu)
    base.py              BUTTONS, Emit, is_action, InputSource, config_index
    keyboard.py          KeyboardInput, KEYMAP, map_event
  controls/            co akcje robią
    commands.py          menu i nawigacja, routing komend pit-wallu
    controls.py          ustawienia z uprawnieniami local/remote
  data_sources/        odczyt danych → data_bus
    toyota_poll_service.py  can_service.py  tpms_service.py
    racebox_service.py  sim_sensor_service.py  replay_service.py
  data_bus/            droga danych w aplikacji
    telemetry_bus.py     roznosi wiadomości do odbiorców (pub/sub w procesie)
    state_store.py       pamięta ostatnią wartość każdego czujnika
  sensors/             definicje kanałów
    sensor_catalog.py  sensor_profiles.py  thresholds.py
  recording/           zapis lokalny
    drive_store.py  local_csv_logger.py
  mqtt/                łączność z pit-wallem
    mqtt_service.py  mqtt_outbox.py
  race/                logika wyścigu
    lap_timing_service.py  track_profile_service.py  timers.py
    stintstats.py  stopdetect.py
  dash/                to, co widzi kierowca
    verdict.py  display_state.py  overlay_manager.py  inbox.py  modules.py
    chart_service.py  projection.py  driver_manager.py  diag.py
    ackflash.py  fonts.py  ui_settings.py
```

`backend/services/` znika.

## Review Focus

1. **`secrets_local.py` leżący w `backend/` na Pi** — po usunięciu `backend/` z `sys.path` (i przeniesieniu `config.py` do korzenia) `from secrets_local import` przestaje go widzieć i MQTT po cichu łączy się bez hasła. Oczekiwane: hasło dalej wczytane, z `backend/` albo z korzenia. Test: Task 1, `tests/test_config_secrets.py`.
2. **Ścieżka `race_config.json` liczona od `__file__`** w `mqtt_service.py` (`"..", ".."`) — po przeniesieniu pliku musi dalej wskazywać katalog repo. Test: Task 1, `test_race_config_path_is_repo_root` (wędruje z plikiem w Task 3).
3. **Leniwe importy wewnątrz funkcji** (`main.py` ~660, ~1016, ~2860–2957, `mqtt_service.py` ~541) — zły import wybucha dopiero gdy kierowca zmieni layout albo ruszy nagrywanie jazdy, nie przy starcie. Test: Task 1, AST-owy `test_backend_modules_imported_with_backend_prefix` (skanuje też importy w funkcjach).
4. **`backend.controls` zmienia znaczenie z modułu na pakiet** — `from backend.controls import build_control_center` musi stać się `from backend.controls.controls import …`, a skrypt nie może podmienić tego drugi raz. Test: Task 3, pełny pytest (`test_controls.py`, `test_dashboard_controls.py`, `test_mqtt_commands.py`) + `test_main_imports_cleanly_without_backend_on_sys_path`.
5. **Ten sam plik załadowany jako dwa moduły** (dziś: `sensor_catalog` i `sensor_profiles` z `main.py` raz z prefiksem, raz bez; `chart_service` w testach jako `backend.services…`, a jego `TelemetryBus` jako `services…`) — dwie kopie stanu modułu. Test: Task 1, `test_main_imports_cleanly_without_backend_on_sys_path`.

---

### Task 1: Jeden styl importów (`backend.xxx`), bez triku z `sys.path`, `config.py` obok `main.py`

Pliki w `backend/` zostają na miejscu; zmieniają się tylko importy i ścieżki.

**Files:**
- Move: `backend/config.py` → `config.py`
- Create: `backend/__init__.py`, `tests/test_import_layout.py`, `tests/test_config_secrets.py`
- Modify: `main.py:8-9` (usunąć `sys.path.insert`), `config.py` (blok secrets), `backend/services/mqtt_service.py:144-145` (ścieżka race_config), `tests/conftest.py:5`, `tools/drive_record.py:14`, `tools/toyota_poll_probe.py:11`, `tools/toyota_speed_bench.py:22`, `docs/architektura-pokladowa.md:281`
- Modify (skryptem): wszystkie `from services…` / `from sensor_catalog…` / `from sensor_profiles…` w `main.py`, `backend/`, `tools/`, `tests/`

**Interfaces:**
- Consumes: —
- Produces: wszystkie moduły dostępne jako `backend.services.<nazwa>`, `backend.<nazwa>` (luźne pliki), `config` (korzeń repo); stała `backend.services.mqtt_service.RACE_CONFIG_PATH: str`.

- [ ] **Step 0: Przygotowanie**

```bash
cd ~/Desktop/chrono-racer/electra-racing-dashboard
git status --short
```
Working tree musi być czysty. Jeśli `sensor_profiles.json` jest zmieniony (dopisane `warningHi`/`alarmHi` przy uruchomieniu aplikacji), użytkownik decyduje: `git checkout sensor_profiles.json` albo osobny commit. Potem:
```bash
git switch -c refactor/backend-layout
./venv/bin/python -m pytest -q --deselect tests/test_keyboard_input.py::test_reader_delivers_presses_from_device
```
Expected: `384 passed`.

- [ ] **Step 1: Napisz testy pilnujące układu**

`tests/test_import_layout.py`:
```python
"""
Guards the backend layout: every backend module is imported one way
(backend.<...>), nothing puts backend/ itself on sys.path, and the tools/
scripts still start. Two import paths for one file mean two module objects
with two copies of their state — this keeps that from coming back.
"""
import ast
import os
import pathlib
import subprocess
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[1]
BACKEND = REPO / "backend"
SCANNED = [REPO / "main.py", REPO / "config.py"] + sorted(
    p for d in ("backend", "tools", "tests") for p in (REPO / d).rglob("*.py")
    if "__pycache__" not in p.parts)
# Top-level names that exist only because backend/ used to be on sys.path.
# secrets_local is the one deliberate fallback (config.py).
LOCAL_TOP = ({p.stem for p in BACKEND.glob("*.py")}
             | {p.name for p in BACKEND.iterdir() if p.is_dir() and not p.name.startswith("__")}
             ) - {"__init__", "secrets_local"}
ENV = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}


def _imports(path):
    """(line, module) for every absolute import in the file, including the
    ones inside functions — a lazy import breaks only when it runs."""
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            for alias in node.names:
                yield node.lineno, alias.name
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            yield node.lineno, node.module


def test_backend_modules_imported_with_backend_prefix():
    bad = [f"{f.relative_to(REPO)}:{line} {mod}"
           for f in SCANNED for line, mod in _imports(f)
           if mod.split(".")[0] in LOCAL_TOP]
    assert bad == []


def test_main_imports_cleanly_without_backend_on_sys_path():
    code = ("import sys, main\n"
            "bad = [p for p in sys.path if p.rstrip('/').endswith('/backend')]\n"
            f"dup = sorted(m for m in sys.modules if m.split('.')[0] in {sorted(LOCAL_TOP)!r})\n"
            "print(bad, dup)")
    r = subprocess.run([sys.executable, "-c", code], cwd=REPO, env=ENV,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().splitlines()[-1] == "[] []"


@pytest.mark.parametrize("tool", ["drive_record", "toyota_poll_probe",
                                  "toyota_speed_bench", "render_console"])
def test_tool_scripts_still_start(tool):
    r = subprocess.run([sys.executable, str(REPO / "tools" / f"{tool}.py"), "--help"],
                       cwd=REPO, env=ENV, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr


def test_race_config_path_is_repo_root():
    from backend.services import mqtt_service
    assert pathlib.Path(mqtt_service.RACE_CONFIG_PATH).resolve() == REPO / "race_config.json"
```

`tests/test_config_secrets.py`:
```python
"""
MQTT_PASS falls back to a gitignored secrets_local.py. On the car it may sit
in backend/ (it used to be found because backend/ was on sys.path) or in the
repo root next to config.py — both must keep working, or the dash silently
connects without a password.
"""
import importlib
import sys
import types

import pytest

import config


@pytest.fixture
def reload_config(monkeypatch):
    monkeypatch.delenv("MQTT_PASS", raising=False)
    yield lambda: importlib.reload(config)
    monkeypatch.undo()
    importlib.reload(config)


def _fake(name, value):
    mod = types.ModuleType(name)
    mod.MQTT_PASS = value
    return mod


def test_secrets_in_backend_dir(monkeypatch, reload_config):
    monkeypatch.setitem(sys.modules, "backend.secrets_local", _fake("backend.secrets_local", "from-backend"))
    assert reload_config().MQTT_PASS == "from-backend"


def test_secrets_in_repo_root(monkeypatch, reload_config):
    monkeypatch.setitem(sys.modules, "backend.secrets_local", None)   # None in sys.modules → ImportError
    monkeypatch.setitem(sys.modules, "secrets_local", _fake("secrets_local", "from-root"))
    assert reload_config().MQTT_PASS == "from-root"


def test_env_wins(monkeypatch, reload_config):
    monkeypatch.setitem(sys.modules, "backend.secrets_local", _fake("backend.secrets_local", "from-backend"))
    monkeypatch.setenv("MQTT_PASS", "from-env")
    assert reload_config().MQTT_PASS == "from-env"
```

- [ ] **Step 2: Uruchom — mają paść**

Run: `./venv/bin/python -m pytest -q tests/test_import_layout.py tests/test_config_secrets.py`
Expected: FAIL — `test_secrets_in_backend_dir` (`'' != 'from-backend'`: `import config` jeszcze działa przez `backend/` w `sys.path`, ale `config` nie zna `backend.secrets_local`), `test_backend_modules_imported_with_backend_prefix` (lista ~60 importów), `test_main_imports_cleanly…` (`bad` zawiera `…/backend`), `test_race_config_path_is_repo_root` (brak `RACE_CONFIG_PATH`). `test_tool_scripts_still_start` przechodzi już dziś — to siatka bezpieczeństwa, nie test TDD.

- [ ] **Step 3: Przenieś `config.py` i przepisz importy skryptem**

```bash
git mv backend/config.py config.py
./venv/bin/python - <<'EOF'
import pathlib, re
REPO = pathlib.Path(".").resolve()
files = [REPO / "main.py"] + [p for d in ("backend", "tools", "tests")
                              for p in (REPO / d).rglob("*.py") if "__pycache__" not in p.parts]
rules = [
    (re.compile(r"^(\s*)from services(\.\w+)? import", re.M), r"\1from backend.services\2 import"),
    (re.compile(r"^(\s*)from (sensor_catalog|sensor_profiles) import", re.M), r"\1from backend.\2 import"),
]
for f in files:
    s = f.read_text(); new = s
    for rx, rep in rules:
        new = rx.sub(rep, new)
    if new != s:
        f.write_text(new); print("rewrote", f.relative_to(REPO))
EOF
```

- [ ] **Step 4: Ręczne poprawki**

`backend/__init__.py` — pusty plik (`touch backend/__init__.py`).

`main.py` — usuń linie 8–9:
```python
# Add backend/ to path so Python can find config, sensor_profiles, services, etc.
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "backend"))
```
`import config` (linia 18) zostaje — `config.py` leży teraz obok `main.py`.

`tests/conftest.py` — usuń linię 5 (`sys.path.insert(0, str(REPO / "backend"))  # …`). Linia 4 (repo root) zostaje.

`tools/drive_record.py:14` i `tools/toyota_poll_probe.py:11`:
```python
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
```
`tools/toyota_speed_bench.py:22`:
```python
sys.path.insert(0, str(ROOT))
```

`config.py` — blok fallbacku hasła (kolejność jak dotąd: `backend/` miał pierwszeństwo, bo był wstawiany na początek `sys.path`):
```python
if not MQTT_PASS:
    # Fallback to a gitignored local secrets file so the broker password is not
    # pinned in version-controlled source. Set MQTT_PASS env to override.
    # backend/secrets_local.py first, then secrets_local.py next to this file.
    try:
        from backend.secrets_local import MQTT_PASS  # noqa: F811
    except ImportError:
        try:
            from secrets_local import MQTT_PASS  # noqa: F811
        except ImportError:
            MQTT_PASS = ""
```

`backend/services/mqtt_service.py` — pod importami na poziomie modułu:
```python
# race_config.json lives in the repo root: backend/<package>/this_file → up three.
RACE_CONFIG_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "race_config.json")
```
i w `__init__` (linie 144–145):
```python
        self._race_cfg_path = RACE_CONFIG_PATH
```

`docs/architektura-pokladowa.md:281`: `` `backend/config.py` `` → `` `config.py` ``.

- [ ] **Step 5: Uruchom wszystko**

Run: `./venv/bin/python -m pytest -q --deselect tests/test_keyboard_input.py::test_reader_delivers_presses_from_device`
Expected: wszystko PASS (384 + 10 nowych). Jeśli `test_backend_modules_imported_with_backend_prefix` wypisze coś, czego skrypt nie złapał, popraw ręcznie na `from backend… import …`.

- [ ] **Step 6: Aplikacja wstaje**

```bash
RACEBOX_ENABLED=0 MQTT_ENABLED=0 ./venv/bin/python -u main.py > /tmp/dash.log 2>&1 &
sleep 10; kill -0 $! && echo RUNNING; kill $!; head -20 /tmp/dash.log
```
Expected: `RUNNING`, w logu `[fonts] …`, `[LapTimingService] started`, brak `ModuleNotFoundError`/`Traceback`. Potem `git checkout sensor_profiles.json; git status --short` — tylko pliki z tego taska (aplikacja przy starcie dopisuje domyślne progi do `sensor_profiles.json`).

- [ ] **Step 7: Commit**

```bash
git add -A backend config.py main.py tests tools docs/architektura-pokladowa.md
git commit -m "refactor: import backend modules one way (backend.*), config.py next to main.py

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: Moduł `backend/inputs/`

**Files:**
- Move: `backend/services/input_source.py` → `backend/inputs/__init__.py`, `backend/services/keyboard_input.py` → `backend/inputs/keyboard.py`
- Create: `backend/inputs/base.py`
- Move: `tests/test_input_source.py` → `tests/test_inputs.py`
- Modify: `tests/test_keyboard_input.py:11-12,33-39`, `main.py` (~1016 `config_index`, ~2957 `make_inputs`, docstring ~853, komentarz ~2955), `config.py` (komentarz przy `INPUTS`), `docs/architektura-pokladowa.md:164`

**Interfaces:**
- Consumes: importy w stylu `backend.services.*` z Task 1.
- Produces: `backend.inputs.make_inputs(names, emit) -> list`, `backend.inputs.SOURCES: dict[str, Callable[[Emit], InputSource]]`, `backend.inputs.config_index(action: str, current: int, count: int) -> Optional[int]` (przeniesione z `keyboard_input` — dotyczy słownika akcji, nie klawiatury; używa go `main.py`), `backend.inputs.base.{BUTTONS, Emit, is_action, InputSource}`, `backend.inputs.keyboard.{KeyboardInput, KEYMAP, map_event, EV_KEY, _EVENT}`.

- [ ] **Step 1: Przenieś testy i przepnij je na nowe importy**

```bash
git mv tests/test_input_source.py tests/test_inputs.py
```
W `tests/test_inputs.py` zamień nagłówek importów na:
```python
import backend.inputs as isrc
from backend.inputs import BUTTONS, config_index, is_action, make_inputs
```
w `test_keyboard_is_registered_and_emits_only_vocabulary` zamień `from backend.services.keyboard_input import KEYMAP` na `from backend.inputs.keyboard import KEYMAP`, popraw docstring modułu na `Tests for backend/inputs/ — the driver-controls contract: …` i dopisz na końcu:
```python
def test_config_index_cycles_and_direct():
    assert config_index("config:+1", 2, 3) == 0
    assert config_index("config:-1", 0, 3) == 2
    assert config_index("config:1", 0, 3) == 1
    assert config_index("config:4", 0, 3) is None   # no 5th layout
    assert config_index("config:+1", 0, 0) is None  # no layouts at all
    assert config_index("Up", 0, 3) is None


def test_package_exports_contract():
    for name in ("BUTTONS", "Emit", "InputSource", "SOURCES",
                 "config_index", "is_action", "make_inputs"):
        assert hasattr(isrc, name), name
```
W `tests/test_keyboard_input.py`: importy (linie 11–12) na
```python
from backend.inputs import keyboard as ki
from backend.inputs.keyboard import EV_KEY, KeyboardInput, map_event
```
usuń `test_config_index_cycles_and_direct` (linie 33–39 — przeniesiony wyżej), docstring na `Tests for backend/inputs/keyboard.py — …`.

- [ ] **Step 2: Uruchom — mają paść**

Run: `./venv/bin/python -m pytest -q tests/test_inputs.py tests/test_keyboard_input.py`
Expected: FAIL — `ModuleNotFoundError: No module named 'backend.inputs'`.

- [ ] **Step 3: Przenieś pliki**

```bash
mkdir -p backend/inputs
git mv backend/services/input_source.py backend/inputs/__init__.py
git mv backend/services/keyboard_input.py backend/inputs/keyboard.py
```

`backend/inputs/base.py` (nowy):
```python
"""
Driver controls — the contract every physical (or virtual) input implements.

An input source turns whatever the driver presses into ACTIONS and hands them to
one callback, `emit(action)`. The dash never knows where an action came from:
a USB numpad today, Zigbee buttons or a steering-wheel box later.

Action vocabulary (the only strings an input may emit):
    "Up" "Down" "Left" "Right" "OK" "Cancel" "Menu"   dash buttons (handle_button)
    "config:+1" / "config:-1"                          next / previous layout
    "config:<n>"                                       layout n (0-based)

The pit-wall remote reaches the same handler over MQTT (`button` command) and is
not an input source here.
"""

from typing import Callable, Optional, Protocol

BUTTONS = ("Up", "Down", "Left", "Right", "OK", "Cancel", "Menu")

Emit = Callable[[str], None]


def is_action(action: str) -> bool:
    """True for every string the contract above allows."""
    if action in BUTTONS:
        return True
    if action.startswith("config:"):
        arg = action[len("config:"):]
        return arg in ("+1", "-1") or arg.isdigit()
    return False


def config_index(action: str, current: int, count: int) -> Optional[int]:
    """Target layout index for a "config:…" action, or None when there is none
    (no configs, or a direct index past the end). ±1 wraps around."""
    if count <= 0 or not action.startswith("config:"):
        return None
    arg = action.split(":", 1)[1]
    if arg in ("+1", "-1"):
        return (current + int(arg)) % count
    idx = int(arg)
    return idx if idx < count else None


class InputSource(Protocol):
    def __init__(self, emit: Emit) -> None: ...
    def start(self) -> None: ...
    def stop(self) -> None: ...
```

`backend/inputs/__init__.py` — zastąp całą zawartość:
```python
"""
Driver controls — which inputs exist and how they are started.

The contract (action vocabulary, InputSource) is in backend/inputs/base.py;
each physical input is one module next to it (keyboard.py today). Adding an
input = one class implementing start()/stop() + one line in SOURCES.

Which inputs run is set by config.INPUTS (env INPUTS, comma-separated).
"""

from typing import Callable

from backend.inputs.base import BUTTONS, Emit, InputSource, config_index, is_action

__all__ = ["BUTTONS", "Emit", "InputSource", "SOURCES",
           "config_index", "is_action", "make_inputs"]


def _keyboard(emit: Emit):
    from backend.inputs.keyboard import KeyboardInput
    return KeyboardInput(emit)


# name in config.INPUTS → factory(emit) -> InputSource
SOURCES: dict[str, Callable[[Emit], InputSource]] = {
    "keyboard": _keyboard,
}


def make_inputs(names, emit: Emit) -> list:
    """Build the configured input sources. Unknown names are reported and
    skipped, so a typo in INPUTS can't stop the dash from starting. Actions
    outside the vocabulary are dropped before they reach the dash."""
    def checked(action: str) -> None:
        if is_action(action):
            emit(action)
        else:
            print(f"[inputs] ignoring unknown action {action!r}")

    out = []
    for name in names:
        name = name.strip()
        if not name:
            continue
        factory = SOURCES.get(name)
        if factory is None:
            print(f"[inputs] unknown input {name!r} — known: {', '.join(SOURCES)}")
            continue
        out.append(factory(checked))
    return out
```

`backend/inputs/keyboard.py`: usuń funkcję `config_index` (cały blok `def config_index … return idx if idx < count else None`), a w docstringu pierwszą linię zmień na:
```
KeyboardInput — drive the dash from a USB keyboard / numpad (an InputSource,
see backend/inputs/base.py for the contract and the action vocabulary).
```

`main.py`: `from backend.services.keyboard_input import config_index` → `from backend.inputs import config_index`; `from backend.services.input_source import make_inputs` → `from backend.inputs import make_inputs`; w komentarzach/docstringach `services/input_source.py` → `backend/inputs/`.
`config.py` (komentarz nad `INPUTS`): `# Driver controls to run (backend/inputs SOURCES), comma-separated.`
`docs/architektura-pokladowa.md:164`: nagłówek `## Sterowanie: backend/inputs/ (base.py + keyboard.py)` w tym samym stylu backticków co sąsiednie nagłówki; w treści tej sekcji podmień nazwy plików tak samo.

- [ ] **Step 4: Uruchom wszystko**

Run: `./venv/bin/python -m pytest -q --deselect tests/test_keyboard_input.py::test_reader_delivers_presses_from_device`
Expected: PASS. Dodatkowo:
```bash
command grep -rn "input_source\|keyboard_input" main.py config.py backend tools tests docs --include=*.py --include=*.md | command grep -v "docs/superpowers"
```
Expected: brak wyników.

- [ ] **Step 5: Aplikacja wstaje** — jak Task 1 Step 6.

- [ ] **Step 6: Commit**

```bash
git add -A backend config.py main.py tests docs/architektura-pokladowa.md
git commit -m "inputs: driver controls as their own package, backend/inputs/

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 3: Pakiety według odpowiedzialności — `services/` i luźne pliki

**Files:**
- Move: 18 plików z `backend/services/` i 16 luźnych plików z `backend/` do `backend/{controls,data_sources,data_bus,sensors,recording,mqtt,race,dash}/` (mapa w skrypcie Step 3)
- Create: `backend/{controls,data_sources,data_bus,sensors,recording,mqtt,race,dash}/__init__.py`
- Delete: `backend/services/__init__.py` (i katalog)
- Modify (skryptem): importy i ścieżki w `main.py`, `config.py`, `backend/`, `tools/`, `tests/`, `docs/**/*.md` poza `docs/superpowers/`
- Modify: `tests/test_import_layout.py`, `docs/architektura-pokladowa.md` (nowa sekcja o strukturze)

**Interfaces:**
- Consumes: `backend.services.<nazwa>` i `backend.<nazwa>` z Task 1, `backend.inputs` z Task 2.
- Produces: `backend.controls.{commands,controls}`, `backend.data_sources.*`, `backend.data_bus.{telemetry_bus,state_store}`, `backend.sensors.*`, `backend.recording.*`, `backend.mqtt.*`, `backend.race.*`, `backend.dash.*` — te same nazwy plików, klas i funkcji co wcześniej. Uwaga: `backend.controls` to od teraz pakiet; klasy są w `backend.controls.controls`.

- [ ] **Step 1: Test na nowy układ**

Dopisz do `tests/test_import_layout.py`:
```python
PACKAGES = ("inputs", "controls", "data_sources", "data_bus", "sensors",
            "recording", "mqtt", "race", "dash")


@pytest.mark.parametrize("package", PACKAGES)
def test_package_exists(package):
    assert (BACKEND / package / "__init__.py").is_file()


def test_no_loose_modules_in_backend():
    # secrets_local.py may sit here on the car (gitignored) — config.py reads it.
    loose = sorted(p.name for p in BACKEND.glob("*.py") if p.name != "secrets_local.py")
    assert loose == ["__init__.py"]


def test_services_package_is_gone():
    assert not list((BACKEND / "services").glob("*.py"))
```

- [ ] **Step 2: Uruchom — mają paść**

Run: `./venv/bin/python -m pytest -q tests/test_import_layout.py`
Expected: FAIL — `test_package_exists[controls|data_sources|data_bus|sensors|recording|mqtt|race|dash]`, `test_no_loose_modules_in_backend` (lista 16 plików), `test_services_package_is_gone`.

- [ ] **Step 3: Przenieś skryptem**

Skrypt uruchamiany **raz** — sprawdza, że pliki są jeszcze na starych miejscach, i każdą podmianę robi jednym przebiegiem regexa po oryginalnym tekście, więc `backend.controls` nie zamieni się w `backend.controls.controls.controls`.

```bash
./venv/bin/python - <<'EOF'
import pathlib, re, subprocess
REPO = pathlib.Path(".").resolve()
BACKEND = REPO / "backend"
SVC = BACKEND / "services"
PACKAGES = {
    "controls":     ["commands", "controls"],
    "data_sources": ["toyota_poll_service", "can_service", "tpms_service",
                     "racebox_service", "sim_sensor_service", "replay_service"],
    "data_bus":     ["telemetry_bus", "state_store"],
    "sensors":      ["sensor_catalog", "sensor_profiles", "thresholds"],
    "recording":    ["drive_store", "local_csv_logger"],
    "mqtt":         ["mqtt_service", "mqtt_outbox"],
    "race":         ["lap_timing_service", "track_profile_service", "timers",
                     "stintstats", "stopdetect"],
    "dash":         ["verdict", "display_state", "overlay_manager", "inbox", "modules",
                     "chart_service", "projection", "driver_manager", "diag",
                     "ackflash", "fonts", "ui_settings"],
}
where = {m: pkg for pkg, ms in PACKAGES.items() for m in ms}
present = ({p.stem for p in SVC.glob("*.py")} | {p.stem for p in BACKEND.glob("*.py")}) \
          - {"__init__", "secrets_local"}
assert present == set(where), f"unmapped or missing: {present ^ set(where)}"

for pkg, ms in PACKAGES.items():
    d = BACKEND / pkg
    d.mkdir(exist_ok=True)
    (d / "__init__.py").touch()
    subprocess.run(["git", "add", str(d / "__init__.py")], check=True)
    for m in ms:
        src = SVC / f"{m}.py" if (SVC / f"{m}.py").exists() else BACKEND / f"{m}.py"
        subprocess.run(["git", "mv", str(src), str(d / f"{m}.py")], check=True)
subprocess.run(["git", "rm", "-q", str(SVC / "__init__.py")], check=True)

names = "|".join(sorted(where, key=len, reverse=True))
rx_from = re.compile(rf"^(\s*)from backend(?:\.services)? import ({names})\b", re.M)
rx_dotted = re.compile(rf"\bbackend\.(?:services\.)?({names})\b")
rx_path = re.compile(rf"\bbackend/(?:services/)?({names})\.py")
rx_relpath = re.compile(rf"(?<![/\w])services/({names})\.py")
targets = ([REPO / "main.py", REPO / "config.py"]
           + [p for d in ("backend", "tools", "tests") for p in (REPO / d).rglob("*.py")
              if "__pycache__" not in p.parts]
           + [p for p in (REPO / "docs").rglob("*.md") if "superpowers" not in p.parts])
for f in targets:
    s = f.read_text()
    new = rx_from.sub(lambda m: f"{m[1]}from backend.{where[m[2]]} import {m[2]}", s)
    new = rx_dotted.sub(lambda m: f"backend.{where[m[1]]}.{m[1]}", new)
    new = rx_path.sub(lambda m: f"backend/{where[m[1]]}/{m[1]}.py", new)
    new = rx_relpath.sub(lambda m: f"backend/{where[m[1]]}/{m[1]}.py", new)
    if new != s:
        f.write_text(new); print("rewrote", f.relative_to(REPO))
EOF
rm -rf backend/services backend/__pycache__   # zostały tylko pliki .pyc
```

Kolejność regexów ma znaczenie: `rx_from` zamienia `from backend import modules` na `from backend.dash import modules` — wynik nie pasuje już do `rx_dotted` (po `backend.` stoi `dash`, nie nazwa modułu). `rx_dotted` łapie `from backend.controls import X`, `backend.services.driver_manager.shutil.copyfile` (string w `monkeypatch.setattr`) i nazwy w komentarzach.

- [ ] **Step 4: Nic nie zostało po starej nazwie**

```bash
command grep -rnE "backend\.services|backend/services|(^|[^/a-z_])services/" main.py config.py backend tools tests docs --include=*.py --include=*.md | command grep -v "docs/superpowers"
```
Expected: brak wyników (albo tylko proza niezwiązana z katalogiem — przejrzyj każde trafienie).

- [ ] **Step 5: Opisz strukturę w dokumentacji**

W `docs/architektura-pokladowa.md`, przed tabelą plików (sekcja z `| backend/data_sources/toyota_poll_service.py | odczyt Corolli |`), dodaj:
```markdown
## Struktura `backend/`

Dane płyną: `data_sources/` → `data_bus/` → odbiorcy (`recording/`, `mqtt/`, `race/`, `dash/`).

| Katalog | Co tam jest |
|---|---|
| `config.py` (korzeń repo) | ustawienia startowe: adresy sprzętu, włączniki (`RACEBOX_ENABLED`, `MQTT_ENABLED`, …), dane MQTT. Czyta go tylko `main.py` |
| `backend/inputs/` | przyciski kierowcy → akcje: kontrakt (`base.py`) i źródła (`keyboard.py`) |
| `backend/controls/` | co akcje robią: menu i nawigacja (`commands.py`), ustawienia z uprawnieniami local/remote (`controls.py`) |
| `backend/data_sources/` | odczyt danych: OBD Corolli, CAN, TPMS, GPS RaceBox, symulator, replay |
| `backend/data_bus/` | `telemetry_bus` roznosi wiadomości po aplikacji (w procesie, bez sieci); `state_store` pamięta ostatnią wartość każdego czujnika |
| `backend/sensors/` | definicje kanałów: katalog, profile czujników, progi alarmów |
| `backend/recording/` | zapis lokalny: baza jazd (SQLite), log CSV |
| `backend/mqtt/` | łączność z pit-wallem przez broker MQTT + kolejka niewysłanych danych. To jeden z odbiorców `data_bus`, nie sama szyna |
| `backend/race/` | okrążenia, profile torów, timery, statystyki stintu, wykrywanie postoju |
| `backend/dash/` | to, co widzi kierowca: verdict, overlaye, inbox, moduły slotów, wykresy, profile kierowców, diagnostyka, czcionki, tryb nocny |

Importy zawsze z prefiksem: `from backend.data_bus.telemetry_bus import TelemetryBus`.
Pilnuje tego `tests/test_import_layout.py`.
```

- [ ] **Step 6: Uruchom wszystko**

Run: `./venv/bin/python -m pytest -q --deselect tests/test_keyboard_input.py::test_reader_delivers_presses_from_device`
Expected: PASS (w tym `test_race_config_path_is_repo_root`, teraz importujący `backend.mqtt.mqtt_service`, i `test_tool_scripts_still_start`).

- [ ] **Step 7: Aplikacja wstaje** — jak Task 1 Step 6, dodatkowo z MQTT włączonym na chwilę, żeby przeszły leniwe importy `mqtt_service` (połączenie może się nie udać — liczy się brak `Traceback`):
```bash
RACEBOX_ENABLED=0 MQTT_ENABLED=1 ./venv/bin/python -u main.py > /tmp/dash.log 2>&1 &
sleep 10; kill -0 $! && echo RUNNING; kill $!; command grep -n "Traceback\|ModuleNotFoundError\|ImportError" /tmp/dash.log
```
Expected: `RUNNING`, grep bez wyników. Potem `git checkout sensor_profiles.json`.

- [ ] **Step 8: Commit**

```bash
git add -A backend config.py main.py tests tools docs
git commit -m "refactor: backend packages by responsibility, no loose modules

controls, data_sources, data_bus, sensors, recording, mqtt, race, dash.

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 4: Weryfikacja na Raspberry Pi

Na Macu nie da się sprawdzić klawiatury (`/dev/input`), OBD, RaceBoxa ani autostartu `labwc`. Ten task robi użytkownik w aucie / na stole z Pi.

**Files:** brak zmian w kodzie (chyba że coś wyjdzie — wtedy poprawka + test w tym samym commicie).

- [ ] **Step 1: Lokalne zmiany na Pi**

```bash
git status --short
```
Jeśli na Pi jest lokalnie zmieniony `backend/config.py` (np. inne `DASH_SCREEN_NAME`, `TPMS_ID_MAP`), zapisz te zmiany (`git diff backend/config.py > /tmp/config.diff`) — po pullu trzeba je przenieść do `config.py` w korzeniu.

- [ ] **Step 2: Wdróż gałąź**

```bash
git stash   # tylko jeśli Step 1 coś pokazał
git fetch && git switch refactor/backend-layout && git pull
find backend -name __pycache__ -type d -exec rm -rf {} +
rmdir backend/services 2>/dev/null; ls backend
```
Expected: w `ls backend` tylko `__init__.py`, pakiety z Docelowego układu i ewentualnie `secrets_local.py`. Sprawdź, gdzie leży `secrets_local.py` (`ls backend/secrets_local.py secrets_local.py`) — oba miejsca są obsługiwane. Lokalne ustawienia z Step 1 nanieś ręcznie na `config.py`.

- [ ] **Step 3: Pełne testy na Linuksie**

Run: `./venv/bin/python -m pytest -q`
Expected: wszystko PASS, w tym `test_reader_delivers_presses_from_device`.

- [ ] **Step 4: Start przez autostart**

Restart sesji (albo `pkill -f "venv/bin/python -u main.py"` — `start-dashboard.sh` sam podniesie aplikację po 2 s). Potem:
```bash
tail -50 app.log
```
Expected: `[keyboard] reading …`, `[ToyotaPoll] …`, `[racebox] …`, przy `MQTT_ENABLED=1` połączenie z hasłem (brak `not authorised`/`bad user name or password`). Brak `Traceback`.

- [ ] **Step 5: Ręcznie w aucie / na stole**

- numpad: strzałki, OK, Cancel, Menu działają; 7/9 i 1–5 zmieniają layout (to idzie przez przeniesione `config_index`),
- `tools/dash_pause.sh` dalej znajduje proces (wzorzec `venv/bin/python -u main.py` się nie zmienił),
- `./venv/bin/python tools/drive_export.py` listuje jazdy.

- [ ] **Step 6: Merge** — po zielonych krokach 1–5 przez superpowers:finishing-a-development-branch.

---

## Poza zakresem (osobne plany, jeśli będą potrzebne)

- Rozbicie `main.py` (~3000 linii; `Dashboard` z `input_action`, `handle_button`, logiką menu) — największy zysk czytelności, ale to zmiana logiki, nie tylko układu.
- Rozdzielenie `controls/commands.py` na nawigację menu i routing komend pit-wallu (`route_extra_command`) — dziś jeden plik robi obie rzeczy.
- Zmiana nazw plików bez sufiksu `_service` / bez powtórzeń (`backend.controls.controls`, `backend.mqtt.mqtt_service`).
- Obsługa kilku klawiatur USB naraz w `KeyboardInput` (dziś czyta tylko `devs[0]`).
