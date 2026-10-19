"""verdict.py — one-sentence verdict for the top strip: the single most
important thing happening on the car right now.

compute_verdict() picks among: alarm (any live channel past its alarm
threshold), call (pit wall confirmed a command <= 2s ago), watch (a channel in
warning, or a pit-wall command still pending/acked-but-not-done), or calm.
"""

CALM = "Wszystko w normie"
PIT_PENDING = "Polecenie z boksu czeka na wykonanie"
MAX_LEN = 60


def channel_state(value, thr):
    """"calm"|"warn"|"alarm" for `value` against threshold dict `thr`,
    honouring direction ("low"|"high") and the two-sided *Hi limits."""
    if thr is None or value is None:
        return "calm"
    d = thr.get("direction", "high")
    w, a, wh, ah = thr.get("warning"), thr.get("alarm"), thr.get("warningHi"), thr.get("alarmHi")
    if d == "low":
        if a is not None and value <= a: return "alarm"
        if ah is not None and value >= ah: return "alarm"
        if w is not None and value <= w: return "warn"
        if wh is not None and value >= wh: return "warn"
    else:
        if a is not None and value >= a: return "alarm"
        if w is not None and value >= w: return "warn"
    return "calm"


def format_value(value, unit):
    """"104 °C", "0.99 λ", "+22 %", "1.71 bar", "13.9 V" — precision fixed
    per unit (the archived console's SensorFeed.qml::fmt did the same): V/bar/λ
    always render at a fixed decimal count regardless of magnitude (so a
    13.9V reading never rounds to "14 V"); % is signed, 0 decimals; anything
    else gets 1 decimal below 10, 0 at/above 10."""
    if unit == "V":
        s = f"{value:.1f}"
    elif unit == "bar":
        s = f"{value:.2f}"
    elif unit == "λ":
        s = f"{value:.2f}"
    elif unit == "%":
        s = f"{value:+.0f}"
    elif abs(value) < 10:
        s = f"{value:.1f}"
    else:
        s = f"{value:.0f}"
    return f"{s} {unit}".strip()


def _cap(text):
    return text if len(text) <= MAX_LEN else text[:MAX_LEN - 1] + "…"


def _severity(ch):
    thr = ch["threshold"]; v = ch["value"]
    rng = (thr.get("max") or 0) - (thr.get("min") or 0) or 1.0
    ref = thr.get("alarm") if channel_state(v, thr) == "alarm" else thr.get("warning")
    return abs(v - ref) / rng if ref is not None else 0.0


def _watch_text(ch):
    st = ch.get("stats")
    if st and st.get("first") is not None:
        delta = ch["value"] - st["first"]
        verb = "rośnie" if delta > 0 else "spada" if delta < 0 else "poza zakresem"
        d = f"{delta:+.0f}" if abs(delta) >= 10 else f"{delta:+.1f}"
        return f"{ch['label']} {verb} — {format_value(ch['value'], ch['unit'])}, {d} w 20 min"
    return f"{ch['label']} poza zakresem — {format_value(ch['value'], ch['unit'])}"


def compute_verdict(channels, takeover):
    """channels: list[dict] = [{"key","label","unit","value","fresh","threshold","stats"}]
    takeover: dict|None = {"text","state": "pending"|"acked"|"done"|None, "acked_ago_secs"}
    -> {"level": "calm|watch|alarm|call", "text": str, "key": str|None}"""
    live = [c for c in channels if c.get("fresh") and c.get("threshold") and c.get("value") is not None]
    alarms = [c for c in live if channel_state(c["value"], c["threshold"]) == "alarm"]
    warns = [c for c in live if channel_state(c["value"], c["threshold"]) == "warn"]
    if alarms:
        c = max(alarms, key=_severity)
        return {"level": "alarm", "text": _cap(f"{c['label']} {format_value(c['value'], c['unit'])} — alarm"), "key": c["key"]}
    if takeover and takeover.get("state") == "acked" and (takeover.get("acked_ago_secs") or 99) <= 2.0:
        return {"level": "call", "text": _cap(f"Boks potwierdził — {takeover.get('text', '')}"), "key": None}
    if warns:
        c = max(warns, key=_severity)
        return {"level": "watch", "text": _cap(_watch_text(c)), "key": c["key"]}
    if takeover and takeover.get("state") in ("pending", "acked"):
        return {"level": "watch", "text": PIT_PENDING, "key": None}
    return {"level": "calm", "text": CALM, "key": None}
