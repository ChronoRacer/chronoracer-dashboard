"""
Launch options the driver changes in Ustawienia › Opcje aplikacji.

They are settings config.py reads at start (docs/configuration.md). The
driver's choices are saved in STATE_DIR/APP_OPTIONS_PATH
(state/app_options.json), a small JSON of text values; config.py reads it
at every start, so a change takes effect when the app starts again, whether
it restarts itself or the launcher starts it after a crash. An option the
environment sets (.env, a launcher flag) wins over the saved value: the
screen shows it locked.

Only what the car's own computer needs is offered. Desk settings (a window,
keys from the window, the simulator's rates) and values that are text, like
addresses, paths and secrets, stay in .env.
"""
import json
import os
import tempfile
from dataclasses import dataclass
from typing import Mapping, Optional

from backend.app.ports import AppOption
from backend.app.restart import AppRestarter

SWITCH = (("0", "wył."), ("1", "wł."))


@dataclass(frozen=True)
class Option:
    key: str
    label: str
    choices: tuple[tuple[str, str], ...] = SWITCH
    unit: str = ""                            # for a value that is not one of the choices


OPTIONS = (
    Option("DRIVE_STORE_ENABLED", "Zapis danych z czujników"),
    Option("KAFKA_ENABLED", "Wysyłka do Chronoracer"),
    Option("KAFKA_EVENTS_ENABLED", "Flagi i komunikaty operatora"),
    Option("RACEBOX_ENABLED", "GPS RaceBox"),
    Option("KAFKA_FLUSH_INTERVAL", "Wysyłka do Chronoracer co",
           (("0.25", "0,25 s"), ("0.5", "0,5 s"), ("1", "1 s"), ("2", "2 s")), "s"),
    Option("OPERATOR_MESSAGE_MAX_LATE_S", "Komunikat operatora spóźniony do",
           (("5", "5 s"), ("10", "10 s"), ("30", "30 s"), ("60", "60 s")), "s"),
)
BY_KEY = {o.key: o for o in OPTIONS}


class StateOptions:
    """OptionsPort (backend/app/ports.py) on the JSON file at `path`.
    `running` is what this run of the app uses (config.py's values by name)."""

    def __init__(self, path: str, running: Mapping[str, object], restarter: AppRestarter,
                 environ: Optional[Mapping[str, str]] = None):
        self._path = path
        self._running = running
        self._restarter = restarter
        self._environ = os.environ if environ is None else environ

    def options(self) -> list[AppOption]:
        saved = self._saved()
        out = []
        for o in OPTIONS:
            now = _as_value(o, self._running.get(o.key))
            if o.key in self._environ:
                value = self._environ[o.key]
                out.append(AppOption(o.key, o.label, o.choices, value, _text(o, value), False, locked=True))
                continue
            value = saved.get(o.key, now)
            out.append(AppOption(o.key, o.label, o.choices, value, _text(o, value), not _same(o, value, now)))
        return out

    def set(self, key: str, value: str) -> None:
        option = BY_KEY.get(key)
        if option is None or value not in [v for v, _ in option.choices]:
            raise ValueError(f"{key}={value} is not a launch option")
        if key in self._environ:
            raise ValueError(f"{key} is set in the environment, which wins")
        saved = self._saved()
        saved[key] = value
        self._write(saved)

    def restart(self) -> None:
        self._restarter.restart()

    def _saved(self) -> dict[str, str]:
        try:
            with open(self._path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return {}
        if not isinstance(data, dict):
            return {}
        return {k: v for k, v in data.items() if k in BY_KEY and isinstance(v, str)}

    def _write(self, saved: dict[str, str]) -> None:
        """The whole file or nothing."""
        folder = os.path.dirname(os.path.abspath(self._path))
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=".app_options.")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(dict(sorted(saved.items())), f, indent=2)
                f.write("\n")
            os.replace(tmp, self._path)
        except OSError:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise


def _as_value(option: Option, running: object) -> str:
    """This run's value as the file would hold it."""
    if isinstance(running, bool):
        return "1" if running else "0"
    if isinstance(running, (int, float)):
        for value, _ in option.choices:
            if _number(value) == float(running):
                return value
        return f"{running:g}"
    return str(running) if running is not None else ""


def _number(value: str) -> Optional[float]:
    try:
        return float(value)
    except ValueError:
        return None


def _same(option: Option, a: str, b: str) -> bool:
    if option.choices == SWITCH:
        return (a == "1") == (b == "1")
    na, nb = _number(a), _number(b)
    return na == nb if na is not None and nb is not None else a == b


def _text(option: Option, value: str) -> str:
    if option.choices == SWITCH:
        return "wł." if value == "1" else "wył."
    for v, text in option.choices:
        if _same(option, v, value):
            return text
    return f"{value.replace('.', ',')} {option.unit}".strip()
