"""
Ustawienia — configuration done with the car stopped (nothing here times a
lap or records a session):

  SettingsScreen       the four entries, with what each holds now
  ProfilesScreen       driver profiles: activate, delete, + new
  LayoutsScreen        the active driver's gauge layouts: edit, rename, delete, + new
  LayoutEditorScreen   one layout on the dash with editing on — the only place
                       gauges are edited (driver ruling 2026-10-07)
  ChannelLimitsScreen  warning/alarm thresholds per channel
  MessagesScreen       a ready-made message to the pit wall
  Tryb nocny           a switch on the Ustawienia menu itself (no sub-screen)

Every change goes through a port (backend/app/ports.py), so the dash, the
pit-wall mirror and the controls policy see it exactly as before.
"""
from dataclasses import dataclass
from functools import partial
from typing import Callable, Optional, Sequence

from backend.app.ports import (ChannelLimit, DashPort, LayoutsPort, LimitsPort, MessagesPort, NightPort,
                               ProfilesPort)
from backend.menu import formatting
from backend.menu.screen import Screen
from backend.menu.widgets import (Column, ConfirmDialog, InfoDialog, ListScreen, MenuItem, MenuScreen, Row,
                                   TextEntryScreen, ValueEditScreen, ValueField)

NAME_LEN = 20                    # profile and layout names
NEW = ("new",)                   # key of a "+ Nowy …" row: never equal to a name or an index
LAYOUTS = ("układ", "układy", "układów")
CHANNELS = ("kanał", "kanały", "kanałów")
STALE_LAYOUT = "Lista układów zmieniła się — wybierz układ jeszcze raz"


@dataclass(frozen=True)
class SettingsEntry:
    """One line of Ustawienia: its name, what it holds now (beside the name)
    and either the screen it opens or, for a switch, what OK toggles.
    Neither means the app has nothing behind it: the line is shown, greyed out."""
    label: str
    detail: Callable[[], str]
    open: Optional[Callable[[], Screen]]
    toggle: Optional[Callable[[], None]] = None


class SettingsScreen(MenuScreen):
    """The details beside the entries are re-read whenever this menu is back
    on top, so they show a change made one level down."""

    def __init__(self, entries: Sequence[SettingsEntry]):
        self._entries = list(entries)
        super().__init__("Ustawienia", self._items())

    def _items(self) -> list[MenuItem]:
        out = []
        for e in self._entries:
            if e.open is not None:
                out.append(MenuItem(e.label, partial(self._enter, e), e.detail()))
            elif e.toggle is not None:
                out.append(MenuItem(e.label, partial(self._flip, e), e.detail()))
            else:
                out.append(MenuItem(e.label, lambda: None, "niedostępne", False))
        return out

    def _enter(self, entry: SettingsEntry) -> None:
        self.nav.push(entry.open())

    def _flip(self, entry: SettingsEntry) -> None:
        entry.toggle()
        self.items = self._items()           # the detail beside the switch shows the new state

    def on_resume(self) -> None:
        self.items = self._items()


def profiles_entry(profiles: Optional[ProfilesPort]) -> SettingsEntry:
    return SettingsEntry("Profil kierowcy", lambda: profiles.active(),
                         (lambda: ProfilesScreen(profiles)) if profiles is not None else None)


def layouts_entry(layouts: Optional[LayoutsPort], make_editor: Callable[[int, str], Screen]) -> SettingsEntry:
    return SettingsEntry("Układy zegarów", lambda: formatting.plural(len(layouts.layouts()), LAYOUTS),
                         (lambda: LayoutsScreen(layouts, make_editor)) if layouts is not None else None)


def limits_entry(limits: Optional[LimitsPort]) -> SettingsEntry:
    return SettingsEntry("Progi alarmów", lambda: formatting.plural(len(limits.channels()), CHANNELS),
                         (lambda: ChannelLimitsScreen(limits)) if limits is not None else None)


def messages_entry(messages: Optional[MessagesPort]) -> SettingsEntry:
    return SettingsEntry("Wiadomość do boksu", lambda: "",
                         (lambda: MessagesScreen(messages)) if messages is not None else None)


def night_entry(night: Optional[NightPort]) -> SettingsEntry:
    """Tryb nocny: OK flips it, the detail says włączony / wyłączony."""
    if night is None:
        return SettingsEntry("Tryb nocny", lambda: "", None)
    return SettingsEntry("Tryb nocny", lambda: "włączony" if night.is_on() else "wyłączony", None,
                         toggle=lambda: night.set(not night.is_on()))


# ── driver profiles ──────────────────────────────────────────────────────────
class ProfilesScreen(ListScreen):
    def __init__(self, profiles: ProfilesPort):
        super().__init__("Profil kierowcy")
        self._p = profiles

    def columns(self) -> list[Column]:
        return [Column("name", "Profil", 0.7), Column("state", "", 0.3)]

    def load_rows(self) -> list[Row]:
        active = self._p.active()
        rows = [Row({"name": name, "state": "aktywny" if name == active else ""}, name,
                    "active" if name == active else "") for name in self._p.profiles()]
        return rows + [Row({"name": "+ Nowy profil", "state": ""}, NEW, "action")]

    def on_enter(self) -> None:
        self.refresh()
        self.select_key(self._p.active())

    def on_ok(self, row: Row) -> None:
        if row.key == NEW:
            self._create()
        else:
            self._menu(row.key)

    def _create(self) -> None:
        def after(name: str) -> None:
            self.select_key(name)
            self.nav.toast(f"Dodano profil: {name}", "ok")

        self.nav.push(TextEntryScreen("Nowy profil", "Nazwa profilu kierowcy", self._p.create,
                                      max_length=NAME_LEN, after=after))

    def _menu(self, name: str) -> None:
        active = name == self._p.active()
        self.nav.push(MenuScreen(name, [
            MenuItem("Ustaw jako aktywny", partial(self._activate, name), "już aktywny" if active else "",
                     not active),
            MenuItem("Usuń profil", partial(self._ask_delete, name),
                     "aktywnego nie można usunąć" if active else "", not active)]))

    def _activate(self, name: str) -> None:
        self._p.activate(name)
        nav = self.nav
        nav.pop()                                   # the profile's menu; the list comes back re-read
        nav.toast(f"Aktywny profil: {name}", "ok")

    def _ask_delete(self, name: str) -> None:
        def delete() -> None:
            error = self._p.delete(name)
            if error:
                self.nav.push(InfoDialog("Nie usunięto profilu", error, "error"))
                return
            nav = self.nav
            nav.pop()
            nav.toast(f"Usunięto profil: {name}", "ok")

        self.nav.push(ConfirmDialog("Usunąć profil?", f"„{name}” i jego układy zegarów zostaną usunięte.",
                                    delete))


# ── gauge layouts ────────────────────────────────────────────────────────────
class LayoutsScreen(ListScreen):
    """The active driver's layouts. Every action on a layout ends back on this
    list (re-read), never on the layout's menu, whose title may be stale.
    Layouts are addressed by position, so each action first checks the
    position still holds the layout the menu was opened for — the pit wall
    may switch the driver profile in the meantime."""

    def __init__(self, layouts: LayoutsPort, make_editor: Callable[[int, str], Screen]):
        super().__init__("Układy zegarów")
        self._l = layouts
        self._make_editor = make_editor

    def columns(self) -> list[Column]:
        return [Column("nr", "Nr", 0.08, "right"), Column("name", "Nazwa", 0.32), Column("modules", "Moduły", 0.6)]

    def load_rows(self) -> list[Row]:
        active = self._l.active_index()
        rows = [Row({"nr": str(i + 1), "name": info.name, "modules": " · ".join(info.modules)}, i,
                    "active" if i == active else "") for i, info in enumerate(self._l.layouts())]
        return rows + [Row({"nr": "", "name": "+ Nowy układ", "modules": ""}, NEW, "action")]

    def on_enter(self) -> None:
        self.refresh()
        self.select_key(self._l.active_index())

    def on_ok(self, row: Row) -> None:
        count = len(self.rows) - 1                       # the last row is "+ Nowy układ"
        if row.key == NEW:
            self._add(count)
        else:
            self._menu(row.key, row.cells["name"], count)

    def _add(self, count: int) -> None:
        def after(name: str) -> None:
            self.select_key(self._l.active_index())     # the new layout is the active one
            self.nav.toast(f"Dodano układ: {name}", "ok")

        self.nav.push(TextEntryScreen("Nowy układ", "Nazwa nowego układu (kopia aktywnego)", self._l.add,
                                      initial=f"Układ {count + 1}", max_length=NAME_LEN, after=after))

    def _menu(self, index: int, name: str, count: int) -> None:
        only = count <= 1
        self.nav.push(MenuScreen(name, [
            MenuItem("Edytuj zegary", partial(self._edit, index, name)),
            MenuItem("Zmień nazwę", partial(self._rename, index, name)),
            MenuItem("Usuń układ", partial(self._ask_delete, index, name), "jedyny układ" if only else "",
                     not only)]))

    def _still(self, index: int, name: str) -> bool:
        layouts = self._l.layouts()
        return 0 <= index < len(layouts) and layouts[index].name == name

    def _edit(self, index: int, name: str) -> None:
        if not self._still(index, name):
            self.nav.replace(InfoDialog("Nie otwarto układu", STALE_LAYOUT, "error"))
            return
        self.nav.replace(self._make_editor(index, name))   # leaving the editor lands on this list

    def _rename(self, index: int, name: str) -> None:
        def rename(new_name: str) -> Optional[str]:
            return self._l.rename(index, new_name) if self._still(index, name) else STALE_LAYOUT

        def after(new_name: str) -> None:
            nav = self.nav
            nav.pop()                                    # the layout's menu
            nav.toast(f"Zmieniono nazwę: {new_name}", "ok")

        self.nav.push(TextEntryScreen("Zmień nazwę", "Nowa nazwa układu", rename,
                                      initial=name, max_length=NAME_LEN, after=after))

    def _ask_delete(self, index: int, name: str) -> None:
        def delete() -> None:
            if not self._still(index, name):                 # back to the list, re-read, after the dialog
                self.nav.replace(InfoDialog("Nie usunięto układu", STALE_LAYOUT, "error"))
                return
            error = self._l.delete(index)
            if error:
                self.nav.push(InfoDialog("Nie usunięto układu", error, "error"))
                return
            nav = self.nav
            nav.pop()
            nav.toast(f"Usunięto układ: {name}", "ok")

        self.nav.push(ConfirmDialog("Usunąć układ?", f"„{name}” zostanie usunięty.", delete))


EDITOR_HINTS = {
    "rest": "OK wybierz slot · ESC zapisz i wyjdź",
    "section": "←→ slot · ↑↓ moduł · OK menu modułu · ESC zapisz",
    "module": "←→ styl · ↑↓ pozycja/kanał · OK dalej · ESC wstecz",
}


class LayoutEditorScreen(Screen):
    """One layout on the dash with editing on. The dash's own slot and module
    menus do the editing, so the keys go to it, except:
      - at rest ESC or + saves and leaves (ESC acknowledges an alarm first);
      - nothing here switches to another layout: ↑↓ at rest (the dash would
        page through layouts) and the layout keys (config:*) are dropped;
      - + on a slot or module menu is dropped (the dash would open its old
        settings overlay)."""
    kind = "layout_editor"

    def __init__(self, dash: DashPort, index: int, name: str):
        super().__init__(f"Edycja: {name}")
        self._dash = dash
        self._index = index
        self._name = name

    def on_enter(self) -> None:
        self._dash.open_layout(self._index)
        self._dash.set_editable(True)

    def on_leave(self) -> None:
        self._dash.set_editable(False)               # also puts a half-edited slot back at rest

    def view(self) -> dict:
        return {"layout": self._name, "level": self._dash.level()}

    def hint(self) -> str:
        return EDITOR_HINTS.get(self._dash.level(), "ESC wstecz")

    def handle(self, action: str) -> bool:
        if action.startswith("config:"):
            return False
        if self._dash.level() != "rest":
            if action == "Menu":
                return False
            self._dash.send(action)
            return True
        if action == "Cancel" and self._dash.ack_pending():
            self._dash.send(action)                  # an alarm on screen takes ESC first, as on the dash
            return True
        if action in ("Cancel", "Menu"):
            self._dash.save_layout()
            nav = self.nav
            nav.pop()
            nav.toast("Zapisano układ", "ok")
            return True
        if action == "OK":
            self._dash.send(action)
            return True
        return False


# ── alarm thresholds ─────────────────────────────────────────────────────────
def _step(c: ChannelLimit) -> tuple[float, int]:
    """(step, decimals): whole units on a wide scale, tenths on a narrow one (bar, V)."""
    return (1.0, 0) if c.max - c.min > 20 else (0.1, 1)


def _number(value: Optional[float], decimals: int) -> str:
    return "brak" if value is None else f"{value:.{decimals}f}".replace(".", ",")


def threshold_fields(c: ChannelLimit) -> list[ValueField]:
    """Warning and alarm of one channel as editable fields. A missing value
    starts (on →) from the other threshold, else from a point on the
    dangerous side of the range; the range is widened to hold a stored value
    outside it, so the first press never jumps."""
    step, decimals = _step(c)
    values = [v for v in (c.warning, c.alarm) if v is not None]
    lo, hi = min([c.min] + values), max([c.max] + values)
    share = 0.2 if c.direction == "low" else 0.8
    inside = round(round((c.min + share * (c.max - c.min)) / step) * step, decimals)

    def field(label: str, value: Optional[float], other: Optional[float]) -> ValueField:
        start = other if other is not None else inside
        return ValueField(label, value, step, lo, hi, c.unit, decimals, allow_none=True,
                          start=min(max(start, lo), hi))

    return [field("Ostrzeżenie", c.warning, c.alarm), field("Alarm", c.alarm, c.warning)]


class ChannelLimitsScreen(ListScreen):
    def __init__(self, limits: LimitsPort):
        super().__init__("Progi alarmów")
        self._limits = limits
        self._channels: dict[str, ChannelLimit] = {}

    def columns(self) -> list[Column]:
        return [Column("label", "Kanał", 0.46), Column("unit", "Jednostka", 0.14),
                Column("warning", "Ostrzeżenie", 0.2, "right"), Column("alarm", "Alarm", 0.2, "right")]

    def load_rows(self) -> list[Row]:
        channels = self._limits.channels()
        self._channels = {c.key: c for c in channels}
        rows = []
        for c in channels:
            decimals = _step(c)[1]
            rows.append(Row({"label": c.label, "unit": c.unit, "warning": _number(c.warning, decimals),
                             "alarm": _number(c.alarm, decimals)}, c.key))
        return rows

    def empty_text(self) -> str:
        return "Brak kanałów"

    def hint(self) -> str:
        return "↑↓ wybierz · OK zmień · ESC wróć"

    def on_ok(self, row: Row) -> None:
        c = self._channels.get(row.key)
        if c is not None:
            self.nav.push(ValueEditScreen(c.label, threshold_fields(c),
                                          lambda values: self._limits.apply(c.key, values[0], values[1])))


# ── pit-wall message ─────────────────────────────────────────────────────────
class MessagesScreen(MenuScreen):
    def __init__(self, messages: MessagesPort):
        self._messages = messages
        super().__init__("Wiadomość do boksu", [MenuItem(text, partial(self._send, text))
                                                for text in messages.presets()])

    def hint(self) -> str:
        return "↑↓ wybierz · OK wyślij · ESC wróć"

    def _send(self, text: str) -> None:
        self._messages.send(text)
        nav = self.nav
        nav.pop()
        nav.toast(f"Wysłano: {text}", "ok")
