"""
Ustawienia › Opcje aplikacji — the launch options of the car's computer
(backend/app/options.py), changed with the car stopped.

  OptionsScreen  each option with what it is set to; OK flips a switch or
                 opens the list of a choice; "Uruchom ponownie" restarts the
                 app with them, after asking

A change is saved at once (state/app_options.json) and takes effect when the
app starts again: until then the option says "po restarcie". An option the
environment sets (.env, a launcher flag) wins and is greyed out.
"""
from functools import partial
from typing import Optional

from backend.app.ports import AppOption, OptionsPort
from backend.menu import formatting
from backend.menu.screens.settings import SettingsEntry
from backend.menu.widgets import ConfirmDialog, InfoDialog, MenuItem, MenuScreen

TITLE = "Opcje aplikacji"
CHANGES = ("zmiana", "zmiany", "zmian")


def options_entry(options: Optional[OptionsPort]) -> SettingsEntry:
    """The line in Ustawienia; beside it, how many changes wait for a restart."""
    if options is None:
        return SettingsEntry(TITLE, lambda: "", None)

    def detail() -> str:
        waiting = sum(o.pending for o in options.options())
        return f"{formatting.plural(waiting, CHANGES)} po restarcie" if waiting else ""
    return SettingsEntry(TITLE, detail, lambda: OptionsScreen(options))


class OptionsScreen(MenuScreen):
    """Rebuilt after every change and whenever it is back on top."""

    def __init__(self, options: OptionsPort):
        self._options = options
        super().__init__(TITLE, [])
        self._rebuild()

    def on_resume(self) -> None:
        self._rebuild()

    def _rebuild(self) -> None:
        options = self._options.options()
        items = [MenuItem(o.label, partial(self._choose, o), _detail(o), not o.locked) for o in options]
        waiting = sum(o.pending for o in options)
        items.append(MenuItem("Uruchom ponownie", self._ask_restart, _waiting(waiting)))
        self.items = items
        self.index = min(self.index, len(items) - 1)

    def _choose(self, option: AppOption) -> None:
        if option.is_switch:
            self._set(option, "0" if option.value == "1" else "1")
            return
        current = next((i for i, (value, _) in enumerate(option.choices) if value == option.value), 0)
        picker = MenuScreen(option.label, [
            MenuItem(text, partial(self._pick, option, value), "ustawione" if value == option.value else "")
            for value, text in option.choices])
        picker.index = current
        self.nav.push(picker)

    def _pick(self, option: AppOption, value: str) -> None:
        self.nav.pop()                       # the list; this screen is back on top
        self._set(option, value)

    def _set(self, option: AppOption, value: str) -> None:
        try:
            self._options.set(option.key, value)
        except OSError as e:
            self._rebuild()
            self.nav.push(InfoDialog("Nie zapisano opcji", e.strerror or str(e), "error"))
            return
        self._rebuild()

    def _ask_restart(self) -> None:
        self.nav.push(ConfirmDialog("Uruchomić ponownie?", "Aplikacja uruchomi się ponownie z nowymi opcjami.",
                                    self._options.restart))


def _detail(o: AppOption) -> str:
    if o.locked:
        return f"{o.value_text} · ustawione przy starcie"
    return f"{o.value_text} · po restarcie" if o.pending else o.value_text


def _waiting(n: int) -> str:
    """"1 zmiana czeka", "2 zmiany czekają", "5 zmian czeka"; "bez zmian"."""
    if not n:
        return "bez zmian"
    counted = formatting.plural(n, CHANGES)
    return f"{counted} {'czekają' if counted.endswith(CHANGES[1]) else 'czeka'}"
