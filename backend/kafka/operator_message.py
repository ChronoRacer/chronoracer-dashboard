"""
One record of the Kafka `event` topic → the operator's request, or None.

Contract: chronoracer/docs/component-kafka.md#driver-display-records. The key is
the message type in uppercase (or ALL), the value a JSON object:

    key "YELLOW"   value {"action": "show", "text": "Wypadek w zakręcie 3", "duration_s": -1}
    key "YELLOW"   value {"action": "clear"}
    key "ALL"      value {"action": "clear"}

The topic also carries the analysis' alerts and predictions and Relay's
operator events, and the first driver radio wrote plain text under
MSG/BOX/FLAG/PACE. A record that is not exactly an operator record is not an
error here: decode() returns None and the caller skips it.
"""
import json
import unicodedata
from typing import Optional, Union

from backend.dash.operator_messages import (
    DEFAULT_DURATION_S, MAX_DURATION_S, MESSAGE_TYPES, TEXT_MAX, TYPES, UNTIL_CLEARED,
    Clear, ClearAll, Show)

ALL_KEY = "ALL"
_TYPE_BY_KEY = {t.upper(): t for t in TYPES}


def decode(key: Optional[bytes], value: Optional[bytes]) -> Optional[Union[Show, Clear, ClearAll]]:
    try:
        name = key.decode("ascii")
        body = json.loads(value.decode("utf-8"))
    except (AttributeError, UnicodeDecodeError, ValueError):
        return None
    if not isinstance(body, dict):
        return None
    action = body.get("action")
    if name == ALL_KEY:
        return ClearAll() if action == "clear" else None
    type_ = _TYPE_BY_KEY.get(name)
    if type_ is None:
        return None
    if action == "clear":
        return Clear(type_)
    if action != "show":
        return None
    text = _text(body.get("text", ""), required=type_ in MESSAGE_TYPES)
    duration = _duration(body.get("duration_s", DEFAULT_DURATION_S))
    if text is None or duration is None:
        return None
    return Show(type_, text, duration)


def _text(raw, *, required: bool) -> Optional[str]:
    """One line for the display, trimmed; "" for a flag sent without text."""
    if not isinstance(raw, str) or any(unicodedata.category(c) == "Cc" for c in raw):
        return None
    text = raw.strip()
    if len(text) > TEXT_MAX or (required and not text):
        return None
    return text


def _duration(raw) -> Optional[int]:
    if type(raw) is not int:                    # bool is an int in Python; True is not a duration
        return None
    if raw == UNTIL_CLEARED or 1 <= raw <= MAX_DURATION_S:
        return raw
    return None
