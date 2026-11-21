"""
The operator's flags and messages on the driver's screen: the rules, without
Qt and without Kafka (docs/specs/2026-11-16-flagi-i-komunikaty-operatora.md).

A MessageBoard holds the active messages in the order they arrived. What the
driver sees follows from that list alone (layout()): the newest message the
driver has not hidden takes the whole screen, every other one sits in the
strip, oldest on the left. So a newer message pushes the older one to the
strip and, when it ends, the one before it returns, like a stack.

Everything that can happen to a message is one row of RULES: the event, which
active messages it touches, and the strategy applied to those. The rest are
left as they are.

    event        touches                 strategy
    Show         the same type           Remove, then the new message is added
    Clear        the same type           Remove
    ClearAll     every message           Remove
    TimePassed   those whose time is up  Remove
    DriverHide   every message           Hide (to the strip, for good)

The driver cannot end a message: only its time or the operator does.
"""
from dataclasses import dataclass, replace
from typing import Callable, Optional, Protocol

COMMAND_TOPIC = "event/operator_command"   # on the TelemetryBus: a Show, Clear or ClearAll from the operator

UNTIL_CLEARED = -1                 # duration_s of a message that only the operator ends
DEFAULT_DURATION_S = 5
MAX_DURATION_S = 3600
TEXT_MAX = 200
FLAG_TYPES = ("yellow", "red", "green", "blue", "safety", "checkered")
MESSAGE_TYPES = ("box", "pace", "msg")
TYPES = FLAG_TYPES + MESSAGE_TYPES


@dataclass(frozen=True)
class Message:
    type: str
    text: str
    duration_s: int
    arrived: float                 # seconds on the clock passed to MessageBoard.apply
    hidden: bool = False           # moved to the strip by the driver; does not return by itself

    def run_out(self, now: float) -> bool:
        return self.duration_s != UNTIL_CLEARED and now - self.arrived >= self.duration_s


# ── Events ────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Show:
    """The operator shows a flag or a message."""
    type: str
    text: str = ""
    duration_s: int = DEFAULT_DURATION_S


@dataclass(frozen=True)
class Clear:
    """The operator takes one type down."""
    type: str


@dataclass(frozen=True)
class ClearAll:
    """The operator takes everything down."""


@dataclass(frozen=True)
class DriverHide:
    """The driver pressed the button: every message goes to the strip."""


@dataclass(frozen=True)
class TimePassed:
    """The clock moved; messages whose time is up end."""


# ── Strategies: what happens to one active message ────────────────────────────

class Strategy(Protocol):
    def apply(self, message: Message) -> Optional[Message]:
        """The message afterwards, or None when it ends."""


class Remove:
    def apply(self, message: Message) -> Optional[Message]:
        return None


class Hide:
    def apply(self, message: Message) -> Optional[Message]:
        return replace(message, hidden=True)


@dataclass(frozen=True)
class Rule:
    touches: Callable[[object, Message, float], bool]            # (event, message, now)
    strategy: Strategy
    adds: Optional[Callable[[object, float], Message]] = None    # (event, now): a message the event brings


RULES: dict[type, Rule] = {
    Show:       Rule(lambda event, m, now: m.type == event.type, Remove(),
                     adds=lambda event, now: Message(event.type, event.text, event.duration_s, arrived=now)),
    Clear:      Rule(lambda event, m, now: m.type == event.type, Remove()),
    ClearAll:   Rule(lambda event, m, now: True, Remove()),
    TimePassed: Rule(lambda event, m, now: m.run_out(now), Remove()),
    DriverHide: Rule(lambda event, m, now: True, Hide()),
}


@dataclass(frozen=True)
class Layout:
    fullscreen: Optional[Message]          # None: the gauges are visible
    strip: tuple[Message, ...]             # oldest first, i.e. left to right


class MessageBoard:
    def __init__(self):
        self._messages: list[Message] = []          # in arrival order

    def apply(self, event, now: float) -> bool:
        """Apply one event at time `now`. True when what the driver sees changed."""
        rule = RULES[type(event)]
        after = []
        for message in self._messages:
            if rule.touches(event, message, now):
                message = rule.strategy.apply(message)
            if message is not None:
                after.append(message)
        if rule.adds is not None:
            after.append(rule.adds(event, now))
        changed = after != self._messages
        self._messages = after
        return changed

    def layout(self) -> Layout:
        visible = [m for m in self._messages if not m.hidden]
        fullscreen = visible[-1] if visible else None
        return Layout(fullscreen, tuple(m for m in self._messages if m is not fullscreen))
