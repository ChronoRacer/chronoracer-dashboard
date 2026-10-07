import pytest

from backend.shell.navigator import Navigator
from backend.shell.screen import Screen
from backend.shell.widgets import (PICKER, Column, ConfirmDialog, InfoDialog, ListScreen, MenuItem,
                                   MenuScreen, Row, TextEntryScreen, ValueEditScreen, ValueField)


class Root(Screen):
    kind = "root"

    def view(self):
        return {}


def _nav(screen):
    nav = Navigator(Root("Menu"))
    nav.push(screen)
    return nav


# ── menu ─────────────────────────────────────────────────────────────────────
def test_menu_wraps_skips_disabled_and_cancels():
    picked = []
    menu = MenuScreen("Ustawienia", [MenuItem("A", lambda: picked.append("A")),
                                     MenuItem("B", lambda: picked.append("B"), enabled=False),
                                     MenuItem("C", lambda: picked.append("C"))])
    nav = _nav(menu)
    nav.handle("Up")
    assert menu.index == 2
    nav.handle("Down")
    nav.handle("Down")
    nav.handle("OK")
    assert picked == []                                    # B is disabled
    nav.handle("Down")
    nav.handle("OK")
    assert picked == ["C"]
    view = nav.snapshot()["base"]
    assert view["kind"] == "menu" and view["items"][1] == {"label": "B", "detail": "", "enabled": False}
    nav.handle("Cancel")
    assert nav.top.title == "Menu"


# ── list ─────────────────────────────────────────────────────────────────────
class Fruits(ListScreen):
    def __init__(self, data):
        super().__init__("Owoce")
        self.data = data
        self.opened = []

    def columns(self):
        return [Column("name", "Nazwa", 0.7), Column("n", "Ile", 0.3, "right")]

    def load_rows(self):
        return [Row({"name": k, "n": str(v)}, key=k) for k, v in self.data]

    def on_ok(self, row):
        self.opened.append(row.key)

    def detail(self, row):
        return {"title": row.key, "lines": []}

    def empty_text(self):
        return "Brak owoców"


def test_list_cursor_ok_and_refresh_keeps_selection():
    screen = Fruits([("jabłko", 1), ("śliwka", 2), ("gruszka", 3)])
    nav = _nav(screen)
    nav.handle("Down")
    nav.handle("OK")
    assert screen.opened == ["śliwka"]
    screen.data = [("ananas", 9)] + screen.data         # a row added above
    screen.refresh()
    assert screen.current.key == "śliwka"
    view = nav.snapshot()["base"]
    assert view["columns"][1] == {"key": "n", "label": "Ile", "width": 0.3, "align": "right"}
    assert view["detail"] == {"title": "śliwka", "lines": []}


def test_empty_list_view():
    screen = Fruits([])
    nav = _nav(screen)
    nav.handle("Down")
    nav.handle("OK")
    view = nav.snapshot()["base"]
    assert view["index"] == -1 and view["rows"] == [] and view["empty"] == "Brak owoców"
    assert view["detail"] is None and screen.opened == []


# ── text entry ───────────────────────────────────────────────────────────────
def _typing(*actions, apply=None, after=None, **kw):
    saved = []
    screen = TextEntryScreen("Nowy tor", "Nazwa toru",
                             apply or (lambda t: saved.append(t)), after=after, **kw)
    nav = _nav(screen)
    for a in actions:
        nav.handle(a)
    return nav, screen, saved


def test_text_keyboard_typing_with_polish_letters():
    nav, screen, saved = _typing("text:T", "text:o", "text:r", "text:space", "text:Ł", "text:ó",
                                 "text:d", "text:ź", "text:x", "text:backspace", "OK")
    assert saved == ["Tor Łódź"]
    assert nav.top.title == "Menu"                     # closed itself


def test_text_numpad_picker():
    nav, screen, saved = _typing("Down", "Right", "Up", "Right", "Right", "Left")
    assert screen.text == "B" + PICKER[0]
    assert nav.snapshot()["base"]["picker"] == PICKER[0]


def test_text_empty_and_max_length_and_apply_error():
    nav, screen, saved = _typing("text:space", "OK")
    assert screen.error == "Nazwa nie może być pusta" and saved == []
    nav, screen, _ = _typing(*["text:a"] * 5, max_length=3)
    assert screen.text == "aaa" and "3" in screen.error
    nav, screen, _ = _typing("text:X", "OK", apply=lambda t: "Tor o tej nazwie już istnieje")
    assert screen.error == "Tor o tej nazwie już istnieje" and nav.top is screen


def test_text_after_runs_once_closed_and_cancel_closes():
    events = []
    holder = {}
    screen = TextEntryScreen("Nowy tor", "Nazwa", lambda t: None,
                             after=lambda t: events.append((t, holder["nav"].top.title)))
    holder["nav"] = _nav(screen)
    holder["nav"].handle("text:A")
    holder["nav"].handle("OK")
    assert events == [("A", "Menu")]
    nav, screen, saved = _typing("text:A", "Cancel")
    assert saved == [] and nav.top.title == "Menu"


def test_text_collapses_inner_spaces():
    _, _, saved = _typing("text:A", "text:space", "text:space", "text:B", "text:space", "OK")
    assert saved == ["A B"]


# ── dialogs ──────────────────────────────────────────────────────────────────
def test_confirm_defaults_to_no_and_is_modal():
    yes = []
    dialog = ConfirmDialog("Zakończyć jazdę?", "Sesja zostanie zapisana.", lambda: yes.append(1))
    nav = _nav(dialog)
    nav.handle("OK")
    assert yes == [] and nav.top.title == "Menu"
    dialog = ConfirmDialog("Zakończyć jazdę?", "", lambda: yes.append(nav.top.title))
    nav = _nav(dialog)
    nav.handle("text:a")                               # swallowed
    nav.handle("Left")
    nav.handle("OK")
    assert yes == ["Menu"]                             # the dialog was gone before on_yes ran


def test_confirm_overlay_in_snapshot_and_escape():
    dialog = ConfirmDialog("Usunąć tor?", "Tor Poznań", lambda: None)
    nav = _nav(dialog)
    snap = nav.snapshot()
    assert snap["base"]["kind"] == "root" and snap["overlay"]["kind"] == "confirm"
    assert snap["overlay"]["options"] == ["Tak", "Nie"] and snap["overlay"]["index"] == 1
    nav.handle("Cancel")
    assert nav.snapshot()["overlay"] is None


def test_info_dialog_closes_on_ok():
    nav = _nav(InfoDialog("Za krótki przejazd", "Nagraj całe okrążenie.", "error"))
    assert nav.snapshot()["overlay"]["level"] == "error"
    nav.handle("OK")
    assert nav.snapshot()["overlay"] is None


# ── value editor ─────────────────────────────────────────────────────────────
def test_value_editor_steps_limits_none_and_save():
    saved = []
    fields = [ValueField("Ostrzeżenie", 105.0, 1.0, 50.0, 130.0, "°C"),
              ValueField("Alarm", None, 1.0, 50.0, 130.0, "°C", start=113.0)]
    screen = ValueEditScreen("Temp. płynu", fields, lambda v: saved.append(v))
    nav = _nav(screen)
    nav.handle("Right")
    nav.handle("Right")
    assert fields[0].value == 107.0
    nav.handle("Down")
    nav.handle("Left")                                 # still "brak"
    assert fields[1].value is None
    nav.handle("Right")
    assert fields[1].value == 113.0
    view = nav.snapshot()["base"]
    assert view["fields"][0] == {"label": "Ostrzeżenie", "value": "107", "unit": "°C"}
    nav.handle("OK")
    assert saved == [[107.0, 113.0]] and nav.top.title == "Menu"
    assert nav.snapshot()["toast"]["text"] == "Zapisano"


def test_value_editor_below_minimum_is_none_and_error_keeps_screen():
    field = ValueField("Alarm", 50.0, 1.0, 50.0, 130.0)
    screen = ValueEditScreen("X", [field], lambda v: "Alarm musi być wyżej niż ostrzeżenie")
    nav = _nav(screen)
    nav.handle("Left")
    assert field.value is None and field.text() == "brak"
    nav.handle("OK")
    assert screen.error and nav.top is screen
    field2 = ValueField("Ciśnienie", 1.0, 0.1, 0.5, 1.2, decimals=1, allow_none=False)
    s2 = ValueEditScreen("Y", [field2], lambda v: None)
    nav2 = _nav(s2)
    for _ in range(9):
        nav2.handle("Left")
    assert field2.value == pytest.approx(0.5) and field2.text() == "0,5"
    for _ in range(20):
        nav2.handle("Right")
    assert field2.value == pytest.approx(1.2)
