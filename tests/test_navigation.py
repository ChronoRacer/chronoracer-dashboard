from backend.commands import next_view, VIEWS, gauge_menu_should_close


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
