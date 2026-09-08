from backend.commands import next_view, VIEWS, gauge_menu_should_close, takeover_ok_consumes


def test_next_view_moves_without_wrap():
    assert next_view("overview", "Right") == "pit" and next_view("overview", "Left") == "overview"
    assert next_view("diag", "Right") == "diag" and next_view("stop", "Left") == "stint"


def test_next_view_ignores_other_buttons():
    assert next_view("pit", "OK") == "pit" and next_view("pit", "Up") == "pit"


def test_unknown_current_goes_to_overview():
    assert next_view("nope", "Right") == "overview"


# ── LEVEL_GAUGE_MENU OK/Cancel policy (task-8 fix round 2) ──────────────────

def test_single_configkind_ok_and_cancel_close():
    assert gauge_menu_should_close("OK", "single", False) is True
    assert gauge_menu_should_close("Cancel", "single", False) is True
    assert gauge_menu_should_close("none", "single", False) is False  # not OK/Cancel


def test_two_level_configkinds_never_auto_close():
    for kind in ("pair", "multi4", "multi6"):
        assert gauge_menu_should_close("OK", kind, False) is False
        assert gauge_menu_should_close("Cancel", kind, False) is False


def test_keep_open_requested_overrides_single_configkind_ok():
    # Nadzor's "okno" row: OK cycles windowSecs and stays open.
    assert gauge_menu_should_close("OK", "single", True) is False
    assert gauge_menu_should_close("Cancel", "single", True) is False


def test_keep_open_requested_is_moot_for_two_level_kinds():
    assert gauge_menu_should_close("OK", "multi4", True) is False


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
