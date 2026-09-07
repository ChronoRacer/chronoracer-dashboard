"""
route_extra_command — routing for the five pit-wall commands added in Task 9
(tire_targets, fuel_per_lap, pit_target, view, night). Kept separate from the
big if/elif chain in mqtt_service._handle_command so it's trivially unit
testable without an MQTT client / Qt event loop.

Each command maps `(ctype, body)` -> `(bus_topic, payload)` for
TelemetryBus.publish, or None when the command/body isn't recognised (the
caller falls back to the "unhandled command type" log line).
"""

VIEWS = ("overview", "pit", "stint", "stop", "diag")

_TIRE_KEYS = ("fl", "fr", "rl", "rr")


def next_view(current: str, button: str) -> str:
    """Console shell navigation: `Left`/`Right` step through `VIEWS` without
    wrapping at either end; every other button leaves `current` unchanged.
    An unrecognised `current` (shouldn't happen in practice) resets to the
    first view rather than raising."""
    if current not in VIEWS:
        return VIEWS[0]
    idx = VIEWS.index(current)
    if button == "Right":
        return VIEWS[min(idx + 1, len(VIEWS) - 1)]
    if button == "Left":
        return VIEWS[max(idx - 1, 0)]
    return current


_TRUE_STRINGS = {"1", "true", "on", "yes"}
_FALSE_STRINGS = {"0", "false", "off", "no"}


def _to_float(val):
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _to_bool(val):
    if isinstance(val, str):
        s = val.strip().lower()
        if s in _TRUE_STRINGS:
            return True
        if s in _FALSE_STRINGS:
            return False
        return None
    return bool(val)


def route_extra_command(ctype: str, body) -> "tuple[str, dict] | None":
    ctype = (ctype or "").lower()

    if ctype == "tire_targets":
        if not isinstance(body, dict):
            return None
        payload = {}
        for k in _TIRE_KEYS:
            if k in body:
                v = _to_float(body[k])
                if v is not None:
                    payload[k] = v
        if not payload:
            return None
        return ("event/tire_targets", payload)

    if ctype == "fuel_per_lap":
        if isinstance(body, dict):
            body = body.get("pct", body)
        pct = _to_float(body)
        if pct is None:
            return None
        return ("event/fuel_per_lap", {"pct": pct})

    if ctype == "pit_target":
        if isinstance(body, dict):
            body = body.get("seconds", body)
        secs = _to_float(body)
        if secs is None:
            return None
        return ("event/pit_target", {"seconds": secs})

    if ctype == "view":
        if isinstance(body, dict):
            body = body.get("view", body)
        view = str(body).strip().lower()
        if view not in VIEWS:
            return None
        return ("event/set_view", {"view": view})

    if ctype == "night":
        if isinstance(body, dict):
            body = body.get("night", body)
        night = _to_bool(body)
        if night is None:
            return None
        return ("event/night", {"night": night})

    return None
