import pytest

from backend.shell.router import route


@pytest.mark.parametrize("action, expected", [
    ("Up", "Up"), ("OK", "OK"), ("config:+1", "config:+1"), ("Menu", "Menu"),
    ("text:a", None), ("text:Ż", None), ("text:space", None), ("text:9", None), ("text:0", None),
    ("text:1", "config:0"), ("text:8", "config:7"),
    ("text:backspace", "Cancel"),
])
def test_route_outside_a_text_field(action, expected):
    assert route(action, accepts_text=False) == expected


@pytest.mark.parametrize("action", ["text:a", "text:1", "text:space", "text:backspace", "OK", "Up"])
def test_route_inside_a_text_field_is_unchanged(action):
    assert route(action, accepts_text=True) == action
