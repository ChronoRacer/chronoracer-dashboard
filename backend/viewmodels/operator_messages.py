"""The operator's flags and messages, as QML reads them.

Exposed to QML as the `operatorMessages` context property. The operator's
requests arrive on the bus from the Kafka thread (`event/operator_command`,
backend/kafka/event_consumer.py); they wait in a queue and are applied to the
MessageBoard on the GUI thread at the next tick, together with the passing of
time. So the board is only ever touched from one thread, and a request is on
screen at most one tick after it arrived.

The rules are the board's (backend/dash/operator_messages.py). This class
adds how a message is worded for the driver (present()) and the driver's
button: OK or Cancel moves every message to the strip.
"""
import queue
import time
from typing import Callable

from PySide6.QtCore import QObject, Property, QTimer, Signal, Slot

from backend.dash.operator_messages import (
    COMMAND_TOPIC, FLAG_TYPES, DriverHide, Message, MessageBoard, TimePassed)

# The small caption over a message; a flag has none, its colour says what it is.
LABELS = {"box": "BOX", "pace": "TEMPO", "msg": "WIADOMOŚĆ"}
# Bright yellow is too close to the yellow flag to tell apart without words.
DEFAULT_TEXT = {"safety": "SAFETY CAR"}


def present(message: Message) -> dict:
    return {
        "type": message.type,
        "group": "flag" if message.type in FLAG_TYPES else "message",
        "label": LABELS.get(message.type, ""),
        "text": message.text or DEFAULT_TEXT.get(message.type, ""),
    }


class OperatorMessagesViewModel(QObject):
    changed = Signal()

    def __init__(self, bus, *, clock: Callable[[], float] = time.monotonic, tick_ms: int = 42):
        super().__init__()
        self._clock = clock
        self._board = MessageBoard()
        self._pending: queue.SimpleQueue = queue.SimpleQueue()
        self._fullscreen: dict = {}
        self._strip: list = []
        bus.subscribe(COMMAND_TOPIC, self._on_command)

        self.timer = QTimer()
        self.timer.timeout.connect(self.tick)
        self.timer.start(tick_ms)

    def _on_command(self, topic: str, command) -> None:
        """Any thread: only queue it."""
        self._pending.put(command)

    @Slot()
    def tick(self):
        now = self._clock()
        changed = False
        while True:
            try:
                command = self._pending.get_nowait()
            except queue.Empty:
                break
            changed |= self._board.apply(command, now)
        changed |= self._board.apply(TimePassed(), now)
        if changed:
            self._publish()

    def _publish(self) -> None:
        layout = self._board.layout()
        self._fullscreen = present(layout.fullscreen) if layout.fullscreen else {}
        self._strip = [present(m) for m in layout.strip]
        self.changed.emit()

    # ---------- WHAT QML READS ----------
    @Property("QVariantMap", notify=changed)
    def fullscreen(self):
        """The message on the whole gauge screen: {type, group, label, text}, or {}."""
        return self._fullscreen

    @Property(bool, notify=changed)
    def hasFullscreen(self):
        return bool(self._fullscreen)

    @Property("QVariantList", notify=changed)
    def strip(self):
        """The other active messages, left to right."""
        return self._strip

    @Property(bool, notify=changed)
    def hasStrip(self):
        return bool(self._strip)

    # ---------- THE DRIVER'S BUTTON ----------
    def hide_pending(self) -> bool:
        """A message covers the gauges: OK or Cancel would hide it."""
        return bool(self._fullscreen)

    def consume_button(self, button: str) -> bool:
        """OK or Cancel with a message on the whole screen: every message goes
        to the strip and the press is spent."""
        if button not in ("OK", "Cancel") or not self._fullscreen:
            return False
        if self._board.apply(DriverHide(), self._clock()):
            self._publish()
        return True
