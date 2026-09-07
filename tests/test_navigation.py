from backend.commands import next_view, VIEWS


def test_next_view_moves_without_wrap():
    assert next_view("overview", "Right") == "pit" and next_view("overview", "Left") == "overview"
    assert next_view("diag", "Right") == "diag" and next_view("stop", "Left") == "stint"


def test_next_view_ignores_other_buttons():
    assert next_view("pit", "OK") == "pit" and next_view("pit", "Up") == "pit"


def test_unknown_current_goes_to_overview():
    assert next_view("nope", "Right") == "overview"
