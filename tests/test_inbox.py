import json
from backend.dash.inbox import Inbox


def test_add_ack_done_roundtrip(tmp_repo):
    ib = Inbox()
    e = ib.add_incoming("f1", "pit", "Box za 2 okrążenia", ts=100.0)
    assert e["acked"] is False and ib.pending()["id"] == "f1"
    assert ib.ack("f1", ts=101.0) and ib.items()[0]["ackedTs"] == 101.0
    assert ib.pending()["id"] == "f1"          # acked ≠ wykonane
    assert ib.mark_done("f1") and ib.pending() is None


def test_persisted_and_reloaded(tmp_repo):
    Inbox().add_incoming("a", "info", "Żółta w sektorze 2")
    assert Inbox().items()[0]["text"] == "Żółta w sektorze 2"
    assert json.loads((tmp_repo / "inbox.json").read_text())[0]["id"] == "a"


def test_duplicate_id_ignored_and_order_newest_first(tmp_repo):
    ib = Inbox()
    ib.add_incoming("a", "info", "1", ts=1); ib.add_incoming("b", "info", "2", ts=2); ib.add_incoming("a", "info", "dup", ts=3)
    assert [i["id"] for i in ib.items()] == ["b", "a"] and len(ib.items()) == 2


def test_max_items(tmp_repo):
    ib = Inbox(max_items=3)
    for i in range(5): ib.add_incoming(str(i), "info", str(i), ts=i)
    assert [i["id"] for i in ib.items()] == ["4", "3", "2"]


def test_outgoing_and_race_flags_do_not_become_pending(tmp_repo):
    ib = Inbox(); ib.add_outgoing("przednie koła ślizgają"); ib.add_incoming("r", "flag", "RED FLAG")
    items = ib.items()
    assert ib.pending() is None
    assert items[0]["id"] == "r" and items[1]["outgoing"] is True


def test_tie_break_later_insertion_first(tmp_repo):
    ib = Inbox()
    ib.add_incoming("a", "info", "1", ts=5)
    ib.add_incoming("b", "info", "2", ts=5)
    assert [i["id"] for i in ib.items()] == ["b", "a"]


def test_clear(tmp_repo):
    ib = Inbox(); ib.add_incoming("a", "info", "x"); ib.clear(); assert ib.items() == [] and Inbox().items() == []


def test_takeover_state_none_when_no_pending(tmp_repo):
    assert Inbox().takeover_state() == {"state": "none"}


def test_takeover_state_pending_then_acked(tmp_repo):
    ib = Inbox()
    ib.add_incoming("f1", "pit", "Box za 2 okrążenia")
    assert ib.takeover_state() == {"id": "f1", "kind": "pit", "text": "Box za 2 okrążenia", "state": "pending"}
    ib.ack("f1")
    assert ib.takeover_state()["state"] == "acked"


def test_takeover_state_none_after_done(tmp_repo):
    ib = Inbox(); ib.add_incoming("f1", "pit", "x"); ib.ack("f1"); ib.mark_done("f1")
    assert ib.takeover_state() == {"state": "none"}


def test_takeover_state_ignores_flag_kind(tmp_repo):
    ib = Inbox(); ib.add_incoming("r", "flag", "RED FLAG")
    assert ib.takeover_state() == {"state": "none"}
