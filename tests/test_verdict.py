from backend.dash.verdict import compute_verdict, channel_state, format_value

THR = {"min": 60, "max": 120, "warning": 102, "alarm": 111, "warningHi": None, "alarmHi": None, "direction": "high", "unit": "°C", "label": "Temperatura cieczy"}
LOW = {"min": 1.4, "max": 2.8, "warning": 1.8, "alarm": 1.6, "warningHi": 2.4, "alarmHi": 2.6, "direction": "low", "unit": "bar", "label": "Tył P"}

def ch(key, value, thr, first=None, fresh=True, label=None):
    return {"key": key, "label": label or thr["label"], "unit": thr["unit"], "value": value, "fresh": fresh, "threshold": thr,
            "stats": None if first is None else {"first": first, "last": value, "min": min(first, value), "max": max(first, value), "n": 10, "slope_per_min": 0.0}}

def test_channel_state_high_and_two_sided():
    assert channel_state(92, THR) == "calm" and channel_state(104, THR) == "warn" and channel_state(112, THR) == "alarm"
    assert channel_state(1.71, LOW) == "warn" and channel_state(1.5, LOW) == "alarm"
    assert channel_state(2.5, LOW) == "warn" and channel_state(2.7, LOW) == "alarm"

def test_calm_text():
    assert compute_verdict([ch("c", 92, THR)], None) == {"level": "calm", "text": "Wszystko w normie", "key": None}

def test_watch_names_channel_with_delta():
    v = compute_verdict([ch("c", 104, THR, first=92)], None)
    assert v["level"] == "watch" and v["key"] == "c"
    assert v["text"] == "Temperatura cieczy rośnie — 104 °C, +12 w 20 min"

def test_alarm_beats_watch():
    v = compute_verdict([ch("c", 104, THR, first=92), ch("t", 1.5, LOW)], None)
    assert v["level"] == "alarm" and v["text"] == "Tył P 1.50 bar — alarm"

def test_pit_pending_is_watch_when_channels_calm():
    v = compute_verdict([ch("c", 92, THR)], {"text": "Box za 2", "state": "pending", "acked_ago_secs": None})
    assert v == {"level": "watch", "text": "Polecenie z boksu czeka na wykonanie", "key": None}

def test_call_for_two_seconds_after_ack():
    v = compute_verdict([ch("c", 92, THR)], {"text": "Box za 2 okrążenia", "state": "acked", "acked_ago_secs": 1.0})
    assert v["level"] == "call" and v["text"] == "Boks potwierdził — Box za 2 okrążenia"
    v2 = compute_verdict([ch("c", 92, THR)], {"text": "Box za 2 okrążenia", "state": "acked", "acked_ago_secs": 3.0})
    assert v2["level"] == "watch"   # acked but not done → still pending execution

def test_text_is_capped_at_60():
    long = dict(THR, label="Bardzo długa nazwa kanału która nie zmieści się w pasie werdyktu")
    assert len(compute_verdict([ch("c", 104, long, first=92)], None)["text"]) <= 60

def test_stale_channel_with_threshold_is_ignored_not_alarm():
    assert compute_verdict([ch("c", 130, THR, fresh=False)], None)["level"] == "calm"

def test_format_value():
    assert format_value(104, "°C") == "104 °C" and format_value(0.987, "λ") == "0.99 λ"
    assert format_value(1.71, "bar") == "1.71 bar" and format_value(22, "%") == "+22 %"
    # Carried item 1 (task-4-brief.md): voltage always renders 1 decimal,
    # even at/above 10 — 13.9 must never round to "14 V".
    assert format_value(13.9, "V") == "13.9 V"
    assert format_value(14.0, "V") == "14.0 V"
