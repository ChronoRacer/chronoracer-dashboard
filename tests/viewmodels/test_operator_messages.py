"""
OperatorMessagesViewModel: the operator's requests come off the bus on the
Kafka thread, are applied on the GUI thread at the next tick, and QML reads
what is on the whole screen and what is in the strip.
"""
import threading

import pytest

from backend.dash.operator_messages import COMMAND_TOPIC, UNTIL_CLEARED, Clear, Show
from backend.data_bus.telemetry_bus import TelemetryBus
from backend.viewmodels.operator_messages import OperatorMessagesViewModel


class Clock:
    def __init__(self, now=0.0):
        self.now = now

    def __call__(self):
        return self.now


@pytest.fixture
def setup(qapp):
    bus, clock = TelemetryBus(), Clock()
    vm = OperatorMessagesViewModel(bus, clock=clock)
    vm.timer.stop()                         # the tests tick by hand
    changes = []
    vm.changed.connect(lambda: changes.append(1))
    return bus, vm, clock, changes


def send(bus, vm, *commands):
    for command in commands:
        bus.publish(COMMAND_TOPIC, command)
    vm.tick()


def test_a_command_from_the_bus_is_on_the_screen_after_the_next_tick(setup):
    bus, vm, _, changes = setup
    bus.publish(COMMAND_TOPIC, Show("yellow", "Wypadek w zakręcie 3", UNTIL_CLEARED))
    assert vm.hasFullscreen is False and changes == []
    vm.tick()
    assert vm.hasFullscreen is True
    assert vm.fullscreen == {"type": "yellow", "group": "flag", "label": "", "text": "Wypadek w zakręcie 3"}
    assert vm.strip == []
    assert changes == [1]


def test_older_messages_are_in_the_strip_oldest_first_with_their_labels(setup):
    bus, vm, _, _ = setup
    send(bus, vm, Show("yellow", "Wypadek", UNTIL_CLEARED), Show("pace", "Oszczędzaj paliwo", UNTIL_CLEARED),
         Show("box", "BOX BOX", 5))
    assert vm.fullscreen == {"type": "box", "group": "message", "label": "BOX", "text": "BOX BOX"}
    assert vm.strip == [
        {"type": "yellow", "group": "flag", "label": "", "text": "Wypadek"},
        {"type": "pace", "group": "message", "label": "TEMPO", "text": "Oszczędzaj paliwo"},
    ]
    assert vm.hasStrip is True


def test_a_timed_message_ends_on_the_clock(setup):
    bus, vm, clock, changes = setup
    send(bus, vm, Show("box", "BOX BOX", 5))
    clock.now = 4.0
    vm.tick()
    assert vm.hasFullscreen is True and changes == [1]
    clock.now = 5.0
    vm.tick()
    assert vm.hasFullscreen is False and vm.fullscreen == {}
    assert changes == [1, 1]


def test_the_operator_clear_takes_the_message_off(setup):
    bus, vm, _, _ = setup
    send(bus, vm, Show("red", "", UNTIL_CLEARED))
    send(bus, vm, Clear("red"))
    assert vm.hasFullscreen is False and vm.hasStrip is False


@pytest.mark.parametrize("button", ["OK", "Cancel"])
def test_ok_or_cancel_hides_every_message_to_the_strip(setup, button):
    bus, vm, _, changes = setup
    send(bus, vm, Show("yellow", "Wypadek", UNTIL_CLEARED), Show("box", "BOX BOX", 60))
    assert vm.hide_pending() is True
    assert vm.consume_button(button) is True
    assert vm.hasFullscreen is False and vm.hide_pending() is False
    assert [m["type"] for m in vm.strip] == ["yellow", "box"]
    assert changes == [1, 1]


def test_a_button_is_not_taken_when_nothing_is_on_the_whole_screen(setup):
    bus, vm, _, _ = setup
    assert vm.consume_button("OK") is False
    send(bus, vm, Show("yellow", "", UNTIL_CLEARED))
    assert vm.consume_button("Left") is False and vm.hasFullscreen is True
    vm.consume_button("OK")
    assert vm.consume_button("OK") is False          # hidden already: OK goes on to the dash


@pytest.mark.parametrize("command, want", [
    (Show("safety", "", UNTIL_CLEARED), {"type": "safety", "group": "flag", "label": "", "text": "SAFETY CAR"}),
    (Show("safety", "Do boksu", UNTIL_CLEARED), {"type": "safety", "group": "flag", "label": "", "text": "Do boksu"}),
    (Show("red", "", UNTIL_CLEARED), {"type": "red", "group": "flag", "label": "", "text": ""}),
    (Show("msg", "Deszcz za 10 minut", 5),
     {"type": "msg", "group": "message", "label": "WIADOMOŚĆ", "text": "Deszcz za 10 minut"}),
])
def test_how_a_message_is_presented(setup, command, want):
    bus, vm, _, _ = setup
    send(bus, vm, command)
    assert vm.fullscreen == want


def test_commands_published_on_another_thread_are_applied_by_the_tick(setup):
    bus, vm, _, _ = setup
    t = threading.Thread(target=lambda: bus.publish(COMMAND_TOPIC, Show("green", "", 5)))
    t.start()
    t.join()
    assert vm.hasFullscreen is False        # nothing touched the board off the GUI thread
    vm.tick()
    assert vm.fullscreen["type"] == "green"
