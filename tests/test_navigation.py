from backend.commands import (next_view, VIEWS, gauge_menu_should_close, takeover_ok_consumes,
                              menu_action, menu_first_level, menu_payload, MENU_ACTIONS,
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

# How the seven modules map onto the machine (backend/modules.py knows
# `styles` and `configKind`; `positions` is what each module's own
# _positionRows() returns — see car/console/modules/*.qml).
MODULE_SHAPES = {
    "nadzor": (2, 1),   # + the "okno" row in style 2 → 2 positions there
    "jeden": (3, 1),
    "dwa": (2, 2),
    "cztery": (1, 4),
    "szesc": (2, 6),
    "opony": (1, 0),
    "wyscig": (1, 0),
}


def test_first_level_skips_style_for_a_single_style_module():
    assert menu_first_level(1) == POSITION
    for n in (2, 3, 7):
        assert menu_first_level(n) == STYLE


def test_every_module_opens_on_the_level_its_style_count_implies():
    from backend.modules import MODULES
    assert {m["name"] for m in MODULES} == set(MODULE_SHAPES)
    for m in MODULES:
        styles, _positions = MODULE_SHAPES[m["name"]]
        assert m["styles"] == styles, m["name"]
        assert menu_first_level(m["styles"]) == (STYLE if styles > 1 else POSITION), m["name"]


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
                     1, 2, 3)
    assert p == {"kind": "list", "mode": "style", "title": "styl — Jeden kanał",
                 "items": [{"name": "łuk", "value": "segmentowy łuk"},
                           {"name": "drabina", "value": ""}],
                 "index": 1, "style": 2, "styleCount": 3}
    assert "cell" not in p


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
# Plain ints standing in for main.py's LEVEL_* constants (kept decoupled from
# main.py — this module must stay importable/testable without Qt). NORMAL=1,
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
