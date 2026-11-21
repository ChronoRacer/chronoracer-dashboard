"""
The operator's flags and messages on the driver's screen
(docs/specs/2026-11-16-flagi-i-komunikaty-operatora.md): the newest one that
the driver has not hidden takes the whole screen, the rest sit in the strip,
oldest on the left. Only time or the operator ends a message; the driver can
only move them to the strip.
"""
import pytest

from backend.dash.operator_messages import (
    UNTIL_CLEARED, Clear, ClearAll, DriverHide, MessageBoard, Show, TimePassed)


def shown(board):
    """(type on the whole screen or None, types in the strip from the left)."""
    lay = board.layout()
    return (lay.fullscreen.type if lay.fullscreen else None, [m.type for m in lay.strip])


def board_with(*events):
    """A board after `events`, each a (time, event) pair."""
    board = MessageBoard()
    for now, event in events:
        board.apply(event, now)
    return board


YELLOW = Show("yellow", "Wypadek w zakręcie 3", UNTIL_CLEARED)
PACE = Show("pace", "Oszczędzaj paliwo", UNTIL_CLEARED)
BOX_5S = Show("box", "BOX BOX", 5)


def test_an_empty_board_shows_the_gauges():
    assert shown(MessageBoard()) == (None, [])


def test_a_message_takes_the_whole_screen():
    board = board_with((0, YELLOW))
    assert shown(board) == ("yellow", [])
    assert board.layout().fullscreen.text == "Wypadek w zakręcie 3"


def test_a_newer_message_moves_the_older_ones_to_the_strip_oldest_on_the_left():
    board = board_with((0, YELLOW), (70, PACE), (72, BOX_5S))
    assert shown(board) == ("box", ["yellow", "pace"])


def test_when_the_screen_message_runs_out_the_newest_from_the_strip_returns():
    board = board_with((0, YELLOW), (70, PACE), (72, BOX_5S))
    board.apply(TimePassed(), 77)
    assert shown(board) == ("pace", ["yellow"])


@pytest.mark.parametrize("now, want", [(4.99, ("box", [])), (5.0, (None, []))])
def test_a_timed_message_lasts_exactly_its_seconds(now, want):
    board = board_with((0, BOX_5S))
    board.apply(TimePassed(), now)
    assert shown(board) == want


def test_an_until_cleared_message_never_runs_out():
    board = board_with((0, YELLOW))
    board.apply(TimePassed(), 100_000)
    assert shown(board) == ("yellow", [])


def test_time_runs_for_a_message_in_the_strip_too():
    board = board_with((0, BOX_5S), (1, PACE))
    board.apply(TimePassed(), 5)
    assert shown(board) == ("pace", [])


def test_a_message_of_an_active_type_replaces_it_as_the_newest():
    board = board_with((0, YELLOW), (1, PACE), (2, Show("yellow", "Olej na torze", UNTIL_CLEARED)))
    assert shown(board) == ("yellow", ["pace"])
    assert board.layout().fullscreen.text == "Olej na torze"


def test_a_replaced_message_counts_its_time_again():
    board = board_with((0, BOX_5S), (4, BOX_5S))
    board.apply(TimePassed(), 6)
    assert shown(board) == ("box", [])
    board.apply(TimePassed(), 9)
    assert shown(board) == (None, [])


def test_the_operator_clears_the_message_on_the_screen():
    board = board_with((0, YELLOW), (1, PACE), (2, Clear("pace")))
    assert shown(board) == ("yellow", [])


def test_the_operator_clears_a_message_in_the_strip():
    board = board_with((0, YELLOW), (1, PACE), (2, BOX_5S), (3, Clear("yellow")))
    assert shown(board) == ("box", ["pace"])


def test_clearing_a_type_that_is_not_active_changes_nothing():
    board = board_with((0, YELLOW))
    assert board.apply(Clear("red"), 1) is False
    assert shown(board) == ("yellow", [])


def test_the_operator_clears_everything():
    board = board_with((0, YELLOW), (1, PACE), (2, BOX_5S), (3, ClearAll()))
    assert shown(board) == (None, [])


def test_the_driver_hides_every_message_to_the_strip_and_sees_the_gauges():
    board = board_with((0, YELLOW), (1, PACE), (2, BOX_5S), (3, DriverHide()))
    assert shown(board) == (None, ["yellow", "pace", "box"])


def test_hidden_messages_do_not_come_back_when_a_later_one_ends():
    board = board_with((0, YELLOW), (1, PACE), (2, DriverHide()), (10, BOX_5S))
    assert shown(board) == ("box", ["yellow", "pace"])
    board.apply(TimePassed(), 15)
    assert shown(board) == (None, ["yellow", "pace"])


def test_a_hidden_message_still_runs_out_and_can_be_cleared():
    board = board_with((0, YELLOW), (1, BOX_5S), (2, DriverHide()))
    board.apply(TimePassed(), 6)
    assert shown(board) == (None, ["yellow"])
    board.apply(Clear("yellow"), 7)
    assert shown(board) == (None, [])


def test_sending_a_hidden_type_again_puts_it_back_on_the_screen():
    board = board_with((0, YELLOW), (1, DriverHide()), (2, YELLOW))
    assert shown(board) == ("yellow", [])


def test_apply_reports_whether_the_screen_changed():
    board = MessageBoard()
    assert board.apply(TimePassed(), 0) is False
    assert board.apply(DriverHide(), 0) is False
    assert board.apply(YELLOW, 0) is True
    assert board.apply(TimePassed(), 1) is False
    assert board.apply(DriverHide(), 2) is True
    assert board.apply(DriverHide(), 3) is False
    assert board.apply(ClearAll(), 4) is True
