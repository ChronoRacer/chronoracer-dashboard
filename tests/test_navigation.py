from backend.controls.commands import (next_view, VIEWS, gauge_menu_should_close, takeover_ok_consumes,
                                       menu_action, menu_first_level, menu_payload, MENU_ACTIONS,
                                       module_menu_available,
                                       MENU_LEVEL_STYLE, MENU_LEVEL_POSITION, MENU_LEVEL_CHANNEL)


def test_next_view_moves_without_wrap():
    assert next_view("overview", "Right") == "pit" and next_view("overview", "Left") == "overview"
    assert next_view("diag", "Right") == "diag" and next_view("stop", "Left") == "stint"


def test_next_view_ignores_other_buttons():
    assert next_view("pit", "OK") == "pit" and next_view("pit", "Up") == "pit"


def test_unknown_current_goes_to_overview():
    assert next_view("nope", "Right") == "overview"


# ── The three-level module menu (USER RULING 2026-09-08) ────────────────────
# Every transition in task-8-followup-brief.md, exercised against the pure
# machine — no Qt, no QML. The seven QML modules execute nothing but what
# menu_action() returns, so these tests are the navigation's real coverage.

STYLE, POSITION, CHANNEL = MENU_LEVEL_STYLE, MENU_LEVEL_POSITION, MENU_LEVEL_CHANNEL

# How the seven modules map onto the machine (backend/dash/modules.py knows
# `styles` and `configKind`; `positions` is what each module's own
# _positionRows() returns — see archive/console/qml/modules/*.qml).
MODULE_SHAPES = {
    "nadzor": (2, 1),   # + the "okno" row in style 2 → 2 positions there
    "jeden": (3, 1),
    "dwa": (2, 2),
    "cztery": (1, 4),
    "szesc": (2, 6),
    "opony": (1, 0),
    "wyscig": (1, 0),
    "mapa": (1, 0),
}


def test_first_level_skips_style_for_a_single_style_module():
    assert menu_first_level(1) == POSITION
    for n in (2, 3, 7):
        assert menu_first_level(n) == STYLE


def test_every_module_opens_on_the_level_its_style_count_implies():
    from backend.dash.modules import MODULES, module_position_count
    assert {m["name"] for m in MODULES} == set(MODULE_SHAPES)
    for m in MODULES:
        styles, positions = MODULE_SHAPES[m["name"]]
        assert m["styles"] == styles, m["name"]
        # The position column is pinned to the registry, not decorative:
        # it is what menu_action() is handed as `position_count`.
        assert module_position_count(m["id"]) == positions, m["name"]
        assert menu_first_level(m["styles"]) == (STYLE if styles > 1 else POSITION), m["name"]


def test_only_modules_with_something_to_configure_open_a_menu():
    from backend.dash.modules import MODULES, module_position_count
    opens = {m["name"]: module_menu_available(m["styles"], module_position_count(m["id"]) > 0)
             for m in MODULES}
    # Opony/Wyścig: one style, fixed channels — OK on their slot must leave
    # the live module on screen (ruling 2026-09-12).
    assert opens == {"nadzor": True, "jeden": True, "dwa": True, "cztery": True,
                     "szesc": True, "opony": False, "wyscig": False, "mapa": False}


def test_style_level_only_listens_to_left_right_and_ok():
    for btn, expected in (("Left", "style_prev"), ("Right", "style_next"),
                          ("OK", "enter_positions"), ("Cancel", "close_save"),
                          ("Up", "ignore"), ("Down", "ignore"), ("Menu", "ignore")):
        assert menu_action(STYLE, btn, 3, 1) == expected, btn


def test_style_level_ok_closes_a_module_with_no_positions():
    # A hypothetical multi-style Opony: style confirmed, nothing deeper.
    assert menu_action(STYLE, "OK", 2, 0) == "close_save"


def test_position_level_moves_the_cursor_and_enters_the_channel_level():
    for btn, expected in (("Up", "cursor_prev"), ("Down", "cursor_next"),
                          ("OK", "enter_channel"), ("Left", "ignore"), ("Right", "ignore")):
        assert menu_action(POSITION, btn, 2, 4) == expected, btn


def test_position_level_ok_cycles_a_value_row_instead_of_entering_level_three():
    # Nadzór's "okno": OK cycles 5/20/60 min in place.
    assert menu_action(POSITION, "OK", 2, 2, True) == "cycle_value"
    assert menu_action(POSITION, "OK", 2, 2, False) == "enter_channel"


def test_position_level_cancel_steps_back_to_style_when_there_is_one():
    assert menu_action(POSITION, "Cancel", 2, 4) == "back_style"


def test_position_level_cancel_closes_when_it_is_the_first_level():
    # styleCount 1 (Cztery): level 2 is where the menu opened.
    assert menu_action(POSITION, "Cancel", 1, 4) == "close_save"


def test_module_without_channels_closes_on_ok_at_its_first_level():
    # Opony/Wyścig: styleCount 1 and no positions at all.
    assert menu_action(POSITION, "OK", 1, 0) == "close_save"
    assert menu_action(POSITION, "Cancel", 1, 0) == "close_save"


def test_channel_level_browses_applies_and_steps_back():
    for btn, expected in (("Up", "cursor_prev"), ("Down", "cursor_next"),
                          ("OK", "apply_channel"), ("Cancel", "back_positions"),
                          ("Left", "ignore"), ("Right", "ignore")):
        assert menu_action(CHANNEL, btn, 2, 4) == expected, btn


def test_every_action_is_one_of_the_declared_ones():
    for level in (STYLE, POSITION, CHANNEL):
        for btn in ("Up", "Down", "Left", "Right", "OK", "Cancel", "Menu", ""):
            for styles in (1, 2):
                for positions in (0, 1, 4):
                    for cycles in (False, True):
                        assert menu_action(level, btn, styles, positions, cycles) in MENU_ACTIONS


def test_a_full_walk_through_cztery_and_back():
    # styleCount 1, 4 cells: opens on level 2, OK into a channel, OK back,
    # Cancel out.
    assert menu_first_level(1) == POSITION
    assert menu_action(POSITION, "Down", 1, 4) == "cursor_next"
    assert menu_action(POSITION, "OK", 1, 4) == "enter_channel"
    assert menu_action(CHANNEL, "Down", 1, 4) == "cursor_next"
    assert menu_action(CHANNEL, "OK", 1, 4) == "apply_channel"   # → level 2
    assert menu_action(POSITION, "Cancel", 1, 4) == "close_save"


def test_a_full_walk_through_jeden_three_styles_one_channel():
    assert menu_first_level(3) == STYLE
    assert menu_action(STYLE, "Right", 3, 1) == "style_next"
    assert menu_action(STYLE, "OK", 3, 1) == "enter_positions"   # → level 2
    assert menu_action(POSITION, "OK", 3, 1) == "enter_channel"  # → level 3
    assert menu_action(CHANNEL, "Cancel", 3, 1) == "back_positions"
    assert menu_action(POSITION, "Cancel", 3, 1) == "back_style"
    assert menu_action(STYLE, "Cancel", 3, 1) == "close_save"


# ── LEVEL_GAUGE_MENU OK/Cancel policy: whether Python ends the flow ─────────

def test_cancel_closes_only_on_the_first_shown_level():
    assert gauge_menu_should_close("Cancel", STYLE, STYLE, True) is True
    assert gauge_menu_should_close("Cancel", POSITION, STYLE, True) is False
    assert gauge_menu_should_close("Cancel", CHANNEL, STYLE, True) is False
    # styleCount 1 — level 2 is the first level.
    assert gauge_menu_should_close("Cancel", POSITION, POSITION, True) is True
    assert gauge_menu_should_close("Cancel", CHANNEL, POSITION, True) is False


def test_ok_closes_only_for_a_module_with_nothing_deeper():
    assert gauge_menu_should_close("OK", POSITION, POSITION, False) is True
    assert gauge_menu_should_close("OK", STYLE, STYLE, False) is True
    assert gauge_menu_should_close("OK", POSITION, POSITION, True) is False
    assert gauge_menu_should_close("OK", CHANNEL, POSITION, False) is False


def test_no_other_button_ever_closes_the_menu():
    for btn in ("Up", "Down", "Left", "Right", "Menu"):
        for level in (STYLE, POSITION, CHANNEL):
            assert gauge_menu_should_close(btn, level, STYLE, True) is False
            assert gauge_menu_should_close(btn, level, POSITION, False) is False


# ── report_ui payload contract (the pit-wall mirror renders all three) ─────

def test_style_payload_shape():
    p = menu_payload("style", "styl — Jeden kanał",
                     [{"name": "łuk", "value": "segmentowy łuk"}, {"name": "drabina", "value": ""}],
                     1, 2, 3, hint="◀ ▶ styl · OK zatwierdź")
    assert p == {"kind": "list", "mode": "style", "title": "styl — Jeden kanał",
                 "items": [{"name": "łuk", "value": "segmentowy łuk"},
                           {"name": "drabina", "value": ""}],
                 "index": 1, "style": 2, "styleCount": 3,
                 "hint": "◀ ▶ styl · OK zatwierdź"}
    assert "cell" not in p


def test_hint_travels_on_every_level_as_given():
    # The mirror renders this verbatim instead of keeping its own copy of
    # the car's keymap — it is generated by the card that shows it
    # (ModuleMenu.hintText) and passed straight through, never rebuilt from
    # the numbers, because it also depends on the row under the cursor and
    # on whether the level is the first one shown.
    rows = [{"name": "kanał", "value": "Coolant"}, {"name": "okno", "value": "5 · [20] · 60 min"}]
    for mode, hint in (("style", "◀ ▶ styl · OK zatwierdź"),
                       ("positions", "▲ ▼ pozycja · OK zmień okno · Cancel wróć"),
                       ("pick", "▲ ▼ kanał · OK zatwierdź · Cancel wróć")):
        assert menu_payload(mode, "t", rows, 1, 1, 2, 1, hint)["hint"] == hint
    # Absent is empty, never missing — the mirror always has the field.
    assert menu_payload("positions", "t", rows, 0, 1, 1, 0)["hint"] == ""


def test_positions_payload_cell_is_always_the_cursor():
    # Ruling 2026-09-11: on "positions", cell carries the same value as
    # index — derived, so a caller cannot make the two disagree.
    rows = [{"name": "komórka 1", "value": "Coolant"},
            {"name": "komórka 2", "value": "Intake"},
            {"name": "komórka 3", "value": "MAP"}]
    p = menu_payload("positions", "pozycje — Cztery kanały", rows, 2, 1, 1, 0)
    assert p["mode"] == "positions" and p["index"] == 2 and p["cell"] == 2
    assert p["items"][2] == {"name": "komórka 3", "value": "MAP"}


def test_indexes_are_zero_based_everywhere():
    # The mirror marks the row at `cell ?? index`; 1-based would be a
    # different row.
    rows = [{"name": "Pole 1", "value": "a"}, {"name": "Pole 2", "value": "b"}]
    assert menu_payload("positions", "t", rows, 0, 1, 1, 0)["index"] == 0
    assert menu_payload("positions", "t", rows, 0, 1, 1, 0)["cell"] == 0
    assert menu_payload("pick", "Pole 1 — wybierz kanał", rows, 0, 1, 1, 0)["cell"] == 0


def test_style_payload_index_and_style_stay_in_step():
    # Ruling 2026-09-11: index is the 0-based style cursor, style the
    # 1-based live style — browsing with ◀ ▶ changes the style itself, so
    # style == index + 1 at every moment. This is how the modules build it
    # (menuGlue.showLevel: cursor = style - 1).
    for style in (1, 2, 3):
        p = menu_payload("style", "styl — Jeden kanał",
                         [{"name": n, "value": ""} for n in ("łuk", "drabina", "typografia")],
                         style - 1, style, 3)
        assert p["style"] == p["index"] + 1
        assert p["styleCount"] == 3 and "cell" not in p


def test_pick_payload_carries_the_cell_it_is_picking_for():
    # On "pick" index and cell are genuinely different things: index is the
    # cursor in the candidate list, cell the position being picked for —
    # and the title has to name that position, since cell is a bare number.
    p = menu_payload("pick", "komórka 2 — wybierz kanał",
                     [{"name": "MAP", "value": "63kPa"}, {"name": "MAF", "value": "18g/s"}],
                     1, 1, 1, 1)
    assert p["mode"] == "pick" and p["cell"] == 1 and p["index"] == 1
    assert p["title"].startswith("komórka 2")


def test_payload_items_are_always_name_value_strings():
    p = menu_payload("positions", "t", [{"name": "okno", "value": "5 · 20 · [60] min"},
                                        {"name": "kanał"}], 0, 1, 2, 0)
    assert p["items"] == [{"name": "okno", "value": "5 · 20 · [60] min"},
                          {"name": "kanał", "value": ""}]


def test_payload_rejects_an_unknown_mode():
    import pytest
    with pytest.raises(ValueError):
        menu_payload("cells", "t", [], 0, 1, 1, 0)


# ── takeover_ok_consumes (Task 9 fix round 2) ────────────────────────────────
# Plain ints standing in for the LEVEL_* constants (backend/viewmodels/levels.py;
# kept decoupled from the view models — this module must stay importable/testable without Qt). NORMAL=1,
# SECTION=2, GAUGE_MENU=3; the rest are legacy-overlay levels (Settings=25,
# sensor list=5, driver profile=26, driver messages=27, GPS map=28) — a
# driver in ANY of these already has a real, visible thing under their
# cursor, and the (now-above-Takeover, per fix round 1's z-order fix) legacy
# overlay ones can't even see the takeover to know why their press vanished.
_NORMAL, _SECTION, _GAUGE_MENU = 1, 2, 3
_BLOCKING_LEVELS = (_SECTION, _GAUGE_MENU, 5, 25, 26, 27, 28)


def test_takeover_ok_consumes_at_normal_when_pending():
    assert takeover_ok_consumes(_NORMAL, False, True, _BLOCKING_LEVELS) is True


def test_takeover_ok_consumes_false_when_not_pending():
    assert takeover_ok_consumes(_NORMAL, False, False, _BLOCKING_LEVELS) is False


def test_takeover_ok_consumes_false_in_settings_overlay():
    assert takeover_ok_consumes(25, False, True, _BLOCKING_LEVELS) is False


def test_takeover_ok_consumes_false_in_gauge_menu():
    assert takeover_ok_consumes(_GAUGE_MENU, False, True, _BLOCKING_LEVELS) is False


def test_takeover_ok_consumes_false_in_section():
    assert takeover_ok_consumes(_SECTION, False, True, _BLOCKING_LEVELS) is False


def test_takeover_ok_consumes_false_for_every_legacy_overlay_level():
    for level in (5, 25, 26, 27, 28):
        assert takeover_ok_consumes(level, False, True, _BLOCKING_LEVELS) is False


def test_takeover_ok_consumes_false_when_flag_overlay_already_active():
    # Belt-and-suspenders: main.handle_button's own hasFlagOverlay branch
    # already consumes OK/Cancel and returns before reaching this fallback,
    # but the pure function shouldn't independently claim NORMAL+pending as
    # consumable while a flag overlay is still up either.
    assert takeover_ok_consumes(_NORMAL, True, True, _BLOCKING_LEVELS) is False


# ── Replaying a real sequence of presses ───────────────────────────────────
# The module and Python read the same press from two sides: the module asks
# menu_action() what it means and moves, Python asks gauge_menu_should_close()
# whether the whole flow ends. They must agree, and Python must ask against
# the level that was on screen when the button went down — main.handle_button
# snapshots it before `buttonPressed.emit`, because the module has already
# moved by the time control comes back. Moving that snapshot after the emit
# breaks the car (Cancel on level 2 would close the whole menu instead of
# stepping back to the style level) while leaving the per-transition tests
# above green, so it needs a test that walks presses rather than one.

def _level_after(level, action):
    """Where the module ends up after executing `action` — the QML side's
    half of the same press (archive/console/qml/modules/*.qml)."""
    return {"enter_positions": POSITION, "enter_channel": CHANNEL,
            "apply_channel": POSITION, "back_positions": POSITION,
            "back_style": STYLE}.get(action, level)


def _replay(presses, style_count, position_count, cycles_rows=()):
    """Walk a press sequence the way the car does, from the module's opening
    level. `cycles_rows` names the presses (by 0-based position in the list)
    made while the cursor sits on a value row (Nadzór's "okno").
    Returns [(button, level_before, action, python_closed, level_after)]."""
    level = menu_first_level(style_count)
    first = menu_first_level(style_count)
    out = []
    for i, button in enumerate(presses):
        before = level
        action = menu_action(before, button, style_count, position_count, i in cycles_rows)
        closed = gauge_menu_should_close(button, before, first, position_count > 0)
        level = _level_after(before, action)
        out.append((button, before, action, closed, level))
        if closed:
            break
    return out


def test_python_and_the_module_agree_on_every_press():
    # The invariant: Python ends the flow exactly when the module's own
    # action says the flow ends. Nothing else may close the menu.
    for style_count in (1, 2, 3):
        for position_count in (0, 1, 2, 4, 6):
            first = menu_first_level(style_count)
            for level in (STYLE, POSITION, CHANNEL):
                for button in ("Up", "Down", "Left", "Right", "OK", "Cancel", "Menu"):
                    for cycles in (False, True):
                        action = menu_action(level, button, style_count, position_count, cycles)
                        closed = gauge_menu_should_close(button, level, first, position_count > 0)
                        assert closed is (action == "close_save"), \
                            (style_count, position_count, level, button, cycles, action, closed)


def test_cancel_on_level_two_steps_back_and_does_not_close():
    # Jeden: 3 styles, 1 channel. Style → position → channel and all the way
    # back out, one Cancel at a time.
    walk = _replay(["OK", "OK", "Cancel", "Cancel", "Cancel"], 3, 1)
    assert [(b, lvl, a, closed) for b, lvl, a, closed, _ in walk] == [
        ("OK",     STYLE,    "enter_positions", False),
        ("OK",     POSITION, "enter_channel",   False),
        ("Cancel", CHANNEL,  "back_positions",  False),
        ("Cancel", POSITION, "back_style",      False),
        ("Cancel", STYLE,    "close_save",      True),
    ]


def test_the_close_decision_must_use_the_level_from_before_the_press():
    # The regression the per-transition tests cannot see: at the third press
    # above the menu is on level 2 with a style level above it, so Cancel
    # steps back. Judged against the level the module has *already* moved to
    # (level 1 == the first level), the same press would close the whole
    # menu and throw the driver out of the flow.
    first = menu_first_level(3)
    level_before, level_after = POSITION, STYLE
    assert gauge_menu_should_close("Cancel", level_before, first, True) is False
    assert gauge_menu_should_close("Cancel", level_after, first, True) is True


def test_cztery_walk_opens_on_positions_and_saves_from_there():
    walk = _replay(["Down", "OK", "Down", "OK", "Cancel"], 1, 4)
    assert [(b, lvl, a, closed) for b, lvl, a, closed, _ in walk] == [
        ("Down",   POSITION, "cursor_next",   False),
        ("OK",     POSITION, "enter_channel", False),
        ("Down",   CHANNEL,  "cursor_next",   False),
        ("OK",     CHANNEL,  "apply_channel", False),  # back to level 2
        ("Cancel", POSITION, "close_save",    True),   # level 2 is its first
    ]


def test_nadzor_walk_cycles_the_window_without_leaving_level_two():
    # Style 2 has two positions: the channel and the "okno" row. The 3rd and
    # 4th presses happen with the cursor on "okno".
    walk = _replay(["OK", "Down", "OK", "OK", "Cancel", "Cancel"], 2, 2,
                   cycles_rows={2, 3})
    assert [(b, lvl, a, closed) for b, lvl, a, closed, _ in walk] == [
        ("OK",     STYLE,    "enter_positions", False),
        ("Down",   POSITION, "cursor_next",     False),
        ("OK",     POSITION, "cycle_value",     False),  # 5 → 20
        ("OK",     POSITION, "cycle_value",     False),  # 20 → 60, still here
        ("Cancel", POSITION, "back_style",      False),
        ("Cancel", STYLE,    "close_save",      True),
    ]


def test_payload_index_is_clamped_to_the_rows_it_addresses():
    rows = [{"name": "komórka 1", "value": "Coolant"}, {"name": "komórka 2", "value": "Intake"}]
    p = menu_payload("positions", "t", rows, 9, 1, 1, 0)
    assert p["index"] == 1 and p["cell"] == 1
    p = menu_payload("positions", "t", rows, -3, 1, 1, 0)
    assert p["index"] == 0 and p["cell"] == 0
    # An empty list still has to produce a sane payload (a module whose
    # candidate list is empty because no sensors are configured yet).
    p = menu_payload("pick", "t", [], 4, 1, 1, 0)
    assert p["items"] == [] and p["index"] == 0


def test_handle_button_snapshots_the_menu_level_before_dispatching_the_press():
    """The ordering the replay tests above depend on, guarded at the source.

    Everything else here is a pure function, so nothing in this file can
    notice if `DashViewModel.handle_button` starts reading `_gaugeMenuLevel` *after*
    `buttonPressed.emit()` — by then the QML module has already moved, and
    Cancel on level 2 would close the whole menu instead of stepping back
    to the style level. This is a crude check for a real regression that no
    behavioural test can reach without a full Qt/QML dashboard.
    """
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "backend" / "viewmodels" / "dash.py").read_text()
    snapshot = src.index("menu_level = self._gaugeMenuLevel")
    emit = src.index("self.buttonPressed.emit(button)")
    assert snapshot < emit, "the menu level must be snapshotted before buttonPressed.emit"
