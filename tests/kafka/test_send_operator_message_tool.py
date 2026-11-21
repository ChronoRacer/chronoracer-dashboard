"""
tools/send_operator_message.py: one operator record onto the `event` topic by
hand, so the car side can be checked before the operator panel exists. The
tool must build exactly what the contract says, and refuse to send what the
car would skip.
"""
import json
import pathlib
import subprocess
import sys

import pytest

from tools.send_operator_message import build_record, deliver

REPO = pathlib.Path(__file__).resolve().parents[2]


def parsed(record):
    key, value = record
    return key, json.loads(value.decode("utf-8"))


def test_show_record_for_a_flag_with_text_until_cleared():
    assert parsed(build_record("show", "yellow", text="Wypadek w zakręcie 3", duration_s=-1)) == (
        b"YELLOW", {"action": "show", "text": "Wypadek w zakręcie 3", "duration_s": -1})


def test_show_record_without_text_and_with_the_default_time():
    assert parsed(build_record("show", "RED")) == (b"RED", {"action": "show", "duration_s": 5})


def test_clear_records():
    assert parsed(build_record("clear", "box")) == (b"BOX", {"action": "clear"})
    assert parsed(build_record("clear", "all")) == (b"ALL", {"action": "clear"})


@pytest.mark.parametrize("kwargs", [
    dict(action="show", type_="flag"),                           # not a type of the contract
    dict(action="show", type_="all", text="x"),                  # ALL only clears
    dict(action="show", type_="box"),                            # a message needs its text
    dict(action="show", type_="red", duration_s=0),
    dict(action="show", type_="red", duration_s=3601),
    dict(action="show", type_="msg", text="x" * 201),
    dict(action="hide", type_="red"),
])
def test_a_record_the_car_would_skip_is_refused(kwargs):
    with pytest.raises(ValueError):
        build_record(**kwargs)


class Producer:
    def __init__(self, error=None, undelivered=0, report=True):
        self.error, self.undelivered, self.report, self.sent = error, undelivered, report, []

    def produce(self, topic, value, key=None, on_delivery=None):
        self.sent.append((topic, key, value))
        self._on_delivery = on_delivery

    def flush(self, timeout=None):
        if self.report:
            self._on_delivery(self.error, None)
        return self.undelivered


def test_deliver_sends_one_record_and_waits_for_the_broker():
    producer = Producer()
    assert deliver(producer, "event", b"ALL", b'{"action": "clear"}') is None
    assert producer.sent == [("event", b"ALL", b'{"action": "clear"}')]


def test_deliver_reports_a_broker_error():
    assert "broker down" in deliver(Producer(error="broker down"), "event", b"ALL", b"{}")


def test_deliver_reports_a_record_that_never_left():
    assert deliver(Producer(undelivered=1, report=False), "event", b"ALL", b"{}") is not None


def test_the_tool_starts():
    r = subprocess.run([sys.executable, str(REPO / "tools" / "send_operator_message.py"), "--help"],
                       cwd=REPO, capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert "clear" in r.stdout and "show" in r.stdout
