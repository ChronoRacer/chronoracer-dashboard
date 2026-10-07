"""
Generic screens the app's pages are built from: a menu, a data list, a text
field, a yes/no dialog, an info dialog and a numeric value editor. Each is
driven by the car's keys only (↑↓←→, OK, ESC, +) — the screen is not a
touch screen — and a text field also takes letters from a keyboard.
"""
from abc import abstractmethod
from dataclasses import dataclass
from typing import Any, Callable, Optional, Sequence

from backend.shell.router import TEXT
from backend.shell.screen import Screen

HINT_MENU = "↑↓ wybierz · OK otwórz · ESC wróć"
HINT_LIST = "↑↓ wybierz · OK otwórz · ESC wróć"
HINT_TEXT = "pisz z klawiatury · ↑↓ znak · → dodaj · ← usuń · OK zapisz · ESC anuluj"
HINT_CONFIRM = "←→ wybierz · OK potwierdź · ESC nie"
HINT_INFO = "OK zamknij"
HINT_VALUES = "↑↓ pole · ←→ zmień · OK zapisz · ESC anuluj"

# Characters reachable with ↑↓ alone, so a name can be typed on the numpad too.
PICKER = "ABCDEFGHIJKLMNOPQRSTUVWXYZĄĆĘŁŃÓŚŹŻ0123456789 -_."


def cycle(index: int, count: int, action: str) -> int:
    """The cursor after Up/Down over `count` rows, wrapping around (-1 when empty)."""
    if count <= 0:
        return -1
    return (index + (-1 if action == "Up" else 1)) % count


# ── menu ─────────────────────────────────────────────────────────────────────
@dataclass
class MenuItem:
    label: str
    on_select: Callable[[], None]
    detail: str = ""
    enabled: bool = True


class MenuScreen(Screen):
    kind = "menu"

    def __init__(self, title: str, items: Sequence[MenuItem],
                 on_cancel: Optional[Callable[[], None]] = None):
        super().__init__(title)
        self.items = list(items)
        self.index = 0
        self._on_cancel = on_cancel

    def view(self) -> dict:
        return {"items": [{"label": i.label, "detail": i.detail, "enabled": i.enabled} for i in self.items],
                "index": self.index if self.items else -1}

    def hint(self) -> str:
        return HINT_MENU

    def handle(self, action: str) -> bool:
        if action in ("Up", "Down"):
            self.index = cycle(self.index, len(self.items), action)
            return True
        if action == "OK":
            if 0 <= self.index < len(self.items) and self.items[self.index].enabled:
                self.items[self.index].on_select()
            return True
        if action == "Cancel":
            (self._on_cancel or self.nav.pop)()
            return True
        return False


# ── list ─────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class Column:
    key: str
    label: str
    width: float = 0.0          # fraction of the table width; 0 = share what is left
    align: str = "left"         # "left" | "right" | "center"


@dataclass
class Row:
    cells: dict
    key: Any = None
    tag: str = ""               # "", "active", "best", "action", "dim"


class ListScreen(Screen):
    """A table with a cursor. Subclasses say what the columns and rows are and
    what OK does; rows are re-read whenever the screen comes back on top."""
    kind = "list"

    def __init__(self, title: str):
        super().__init__(title)
        self.index = 0
        self.rows: list[Row] = []

    @abstractmethod
    def columns(self) -> list[Column]: ...

    @abstractmethod
    def load_rows(self) -> list[Row]: ...

    def on_ok(self, row: Row) -> None:
        """OK on a row."""

    def on_cancel(self) -> None:
        self.nav.pop()

    def detail(self, row: Row) -> Optional[dict]:
        """{"title": str, "lines": [{"label", "value"}]} for the side panel."""
        return None

    def preview(self, row: Row) -> Optional[dict]:
        """A map (spec §5.5 "Map") for the side panel."""
        return None

    def empty_text(self) -> str:
        return "Pusto"

    def hint(self) -> str:
        return HINT_LIST

    @property
    def current(self) -> Optional[Row]:
        return self.rows[self.index] if 0 <= self.index < len(self.rows) else None

    def refresh(self) -> None:
        """Re-read the rows, keeping the cursor on the same row (by key) when it
        is still there."""
        key = self.current.key if self.current is not None else None
        self.rows = list(self.load_rows())
        keys = [r.key for r in self.rows]
        if key is not None and key in keys:
            self.index = keys.index(key)
        else:
            self.index = min(max(self.index, 0), len(self.rows) - 1) if self.rows else 0

    def select_key(self, key: Any) -> None:
        for i, row in enumerate(self.rows):
            if row.key == key:
                self.index = i
                return

    def on_enter(self) -> None:
        self.refresh()

    def on_resume(self) -> None:
        self.refresh()

    def view(self) -> dict:
        row = self.current
        return {
            "columns": [{"key": c.key, "label": c.label, "width": c.width, "align": c.align}
                        for c in self.columns()],
            "rows": [{"cells": dict(r.cells), "tag": r.tag} for r in self.rows],
            "index": self.index if self.rows else -1,
            "empty": self.empty_text(),
            "detail": self.detail(row) if row is not None else None,
            "preview": self.preview(row) if row is not None else None,
        }

    def handle(self, action: str) -> bool:
        if action in ("Up", "Down"):
            if self.rows:
                self.index = cycle(self.index, len(self.rows), action)
            return True
        if action == "OK":
            if self.current is not None:
                self.on_ok(self.current)
            return True
        if action == "Cancel":
            self.on_cancel()
            return True
        return False


# ── text entry ───────────────────────────────────────────────────────────────
class TextEntryScreen(Screen):
    """One text field. Letters, digits and Polish characters come from a
    keyboard; with the numpad alone ↑↓ pick a character and → adds it.
    `apply(text)` saves and returns an error for the driver (the screen stays)
    or None (the screen closes, then `after(text)` runs — that is where the
    caller may navigate or show a toast)."""
    kind = "text"
    accepts_text = True

    def __init__(self, title: str, prompt: str, apply: Callable[[str], Optional[str]],
                 initial: str = "", max_length: int = 24,
                 after: Optional[Callable[[str], None]] = None):
        super().__init__(title)
        self.prompt = prompt
        self.max_length = max_length
        self.text = initial[:max_length]
        self.picker = 0
        self.error = ""
        self._apply = apply
        self._after = after

    def view(self) -> dict:
        return {"prompt": self.prompt, "text": self.text, "picker": PICKER[self.picker],
                "maxLength": self.max_length, "error": self.error}

    def hint(self) -> str:
        return HINT_TEXT

    def _insert(self, char: str) -> None:
        if len(self.text) >= self.max_length:
            self.error = f"Najwyżej {self.max_length} znaków"
            return
        self.text += char
        self.error = ""

    def handle(self, action: str) -> bool:
        if action.startswith(TEXT):
            key = action[len(TEXT):]
            if key == "backspace":
                self.text, self.error = self.text[:-1], ""
            elif key == "space":
                self._insert(" ")
            elif len(key) == 1:
                self._insert(key)
            return True
        if action in ("Up", "Down"):
            self.picker = cycle(self.picker, len(PICKER), action)
            return True
        if action == "Right":
            self._insert(PICKER[self.picker])
            return True
        if action == "Left":
            self.text, self.error = self.text[:-1], ""
            return True
        if action == "OK":
            self._submit()
            return True
        if action == "Cancel":
            self.nav.remove(self)
            return True
        return action != "Menu"

    def _submit(self) -> None:
        value = " ".join(self.text.split())
        if not value:
            self.error = "Nazwa nie może być pusta"
            return
        error = self._apply(value)
        if error:
            self.error = error
            return
        self.nav.remove(self)
        if self._after is not None:
            self._after(value)


# ── dialogs ──────────────────────────────────────────────────────────────────
class ConfirmDialog(Screen):
    """Yes/no over the current page; "no" is preselected, ESC means no."""
    kind = "confirm"
    overlay = True

    def __init__(self, title: str, message: str, on_yes: Callable[[], None],
                 yes: str = "Tak", no: str = "Nie", on_no: Optional[Callable[[], None]] = None):
        super().__init__(title)
        self.message = message
        self.options = [yes, no]
        self.index = 1
        self._on_yes = on_yes
        self._on_no = on_no

    def view(self) -> dict:
        return {"message": self.message, "options": list(self.options), "index": self.index}

    def hint(self) -> str:
        return HINT_CONFIRM

    def handle(self, action: str) -> bool:
        if action in ("Left", "Right", "Up", "Down"):
            self.index = 1 - self.index
        elif action == "OK":
            yes = self.index == 0
            self.nav.remove(self)
            if yes:
                self._on_yes()
            elif self._on_no is not None:
                self._on_no()
        elif action == "Cancel":
            self.nav.remove(self)
            if self._on_no is not None:
                self._on_no()
        return True                       # modal: nothing reaches the page below


class InfoDialog(Screen):
    kind = "message"
    overlay = True

    def __init__(self, title: str, message: str, level: str = "info"):
        super().__init__(title)
        self.message = message
        self.level = level

    def view(self) -> dict:
        return {"message": self.message, "level": self.level}

    def hint(self) -> str:
        return HINT_INFO

    def handle(self, action: str) -> bool:
        if action in ("OK", "Cancel"):
            self.nav.remove(self)
        return True


# ── numeric values ───────────────────────────────────────────────────────────
@dataclass
class ValueField:
    label: str
    value: Optional[float]
    step: float
    minimum: float
    maximum: float
    unit: str = ""
    decimals: int = 0
    allow_none: bool = True          # "brak" (no value) below the minimum
    start: Optional[float] = None    # where → goes from "brak" (default: the minimum)

    def text(self) -> str:
        if self.value is None:
            return "brak"
        return f"{self.value:.{self.decimals}f}".replace(".", ",")


class ValueEditScreen(Screen):
    """A few numbers edited with the arrows (thresholds, for example).
    `on_save(values)` returns an error for the driver or None (then the screen
    closes and shows "Zapisano")."""
    kind = "value_edit"

    def __init__(self, title: str, fields: Sequence[ValueField],
                 on_save: Callable[[list], Optional[str]]):
        super().__init__(title)
        self.fields = list(fields)
        self.index = 0
        self.error = ""
        self._on_save = on_save

    def view(self) -> dict:
        return {"fields": [{"label": f.label, "value": f.text(), "unit": f.unit} for f in self.fields],
                "index": self.index, "error": self.error}

    def hint(self) -> str:
        return HINT_VALUES

    def _adjust(self, f: ValueField, up: bool) -> None:
        if f.value is None:
            if up:
                f.value = f.start if f.start is not None else f.minimum
            return
        value = round(f.value + (f.step if up else -f.step), 6)
        if value < f.minimum:
            value = None if f.allow_none else f.minimum
        elif value > f.maximum:
            value = f.maximum
        f.value = value

    def handle(self, action: str) -> bool:
        if action in ("Up", "Down"):
            self.index = cycle(self.index, len(self.fields), action)
        elif action in ("Left", "Right") and self.fields:
            self._adjust(self.fields[self.index], action == "Right")
            self.error = ""
        elif action == "OK":
            error = self._on_save([f.value for f in self.fields])
            if error:
                self.error = error
            else:
                nav = self.nav
                nav.remove(self)
                nav.toast("Zapisano", "ok")
        elif action == "Cancel":
            self.nav.remove(self)
        else:
            return False
        return True
