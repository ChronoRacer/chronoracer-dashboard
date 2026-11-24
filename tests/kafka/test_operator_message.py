"""
One record of the `event` topic → what the operator asked for. Contract:
chronoracer/docs/component-kafka.md#driver-display-records. The topic is shared
with the analysis and with Relay, and the old driver radio wrote plain text,
so everything that is not exactly an operator record must be skipped.
"""
import json

import pytest

from backend.dash.operator_messages import Clear, ClearAll, Show
from backend.kafka.operator_message import decode


def record(value) -> bytes:
    return json.dumps(value).encode("utf-8")


@pytest.mark.parametrize("key, value, want", [
    (b"YELLOW", {"action": "show", "text": "Wypadek w zakręcie 3", "duration_s": -1},
     Show("yellow", "Wypadek w zakręcie 3", -1)),
    (b"RED", {"action": "show", "duration_s": 30}, Show("red", "", 30)),
    (b"BOX", {"action": "show", "text": "BOX BOX — zjedź w tym okrążeniu"},
     Show("box", "BOX BOX — zjedź w tym okrążeniu", 5)),
    (b"CHECKERED", {"action": "show", "text": "  "}, Show("checkered", "", 5)),
    (b"PACE", {"action": "show", "text": "  Atakuj ", "duration_s": 1}, Show("pace", "Atakuj", 1)),
    (b"MSG", {"action": "show", "text": "x" * 200, "duration_s": 3600}, Show("msg", "x" * 200, 3600)),
    (b"SAFETY", {"action": "show", "sent_by": "ops", "v": 2}, Show("safety", "", 5)),
    (b"YELLOW", {"action": "clear"}, Clear("yellow")),
    (b"BOX", {"action": "clear", "text": 7, "duration_s": 99999}, Clear("box")),
    (b"ALL", {"action": "clear"}, ClearAll()),
])
def test_an_operator_record_is_decoded(key, value, want):
    assert decode(key, record(value)) == want


@pytest.mark.parametrize("key, value", [
    (b"FLAG", {"action": "show", "text": "Żółta flaga"}),          # the old driver radio kind
    (b"yellow", {"action": "show"}),                               # keys are uppercase
    (b"ENGINE_COOLANT_TEMPERATURE", {"name": "x", "value": 1.0, "state": "RED"}),   # an analysis alert
    (b"YELLOW", {"text": "no action"}),
    (b"YELLOW", {"action": "hide"}),
    (b"ALL", {"action": "show", "text": "x"}),
    (b"BOX", {"action": "show"}),                                  # a message needs its text
    (b"MSG", {"action": "show", "text": "   "}),
    (b"MSG", {"action": "show", "text": 5}),
    (b"MSG", {"action": "show", "text": "x" * 201}),
    (b"MSG", {"action": "show", "text": "two\nlines"}),
    (b"MSG", {"action": "show", "text": "bell\x07"}),
    (b"RED", {"action": "show", "duration_s": 0}),
    (b"RED", {"action": "show", "duration_s": -2}),
    (b"RED", {"action": "show", "duration_s": 3601}),
    (b"RED", {"action": "show", "duration_s": 5.5}),
    (b"RED", {"action": "show", "duration_s": "5"}),
    (b"RED", {"action": "show", "duration_s": True}),
    (b"RED", {"action": "show", "duration_s": None}),
    (b"RED", ["show"]),
    (b"RED", "show"),
])
def test_a_record_outside_the_contract_is_skipped(key, value):
    assert decode(key, record(value)) is None


@pytest.mark.parametrize("key, value", [
    (None, b'{"action": "clear"}'),
    (b"YELLOW", None),
    (b"BOX", "BOX BOX — zjedź w tym okrążeniu".encode("utf-8")),   # plain text of the old convention
    (b"BOX", b""),
    (b"\xff\xfe", b'{"action": "clear"}'),
    (b"YELLOW", b'{"action": "show", "text": "\xff"}'),
])
def test_bytes_that_are_not_an_operator_record_are_skipped(key, value):
    assert decode(key, value) is None
