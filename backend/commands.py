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


_TWO_LEVEL_MENU_KINDS = ("pair", "multi4", "multi6")


def gauge_menu_should_close(button: str, config_kind, keep_open_requested: bool) -> bool:
    """LEVEL_GAUGE_MENU's OK/Cancel policy (task-8 fix round 2), pulled out
    of main.handle_button so it's unit testable without Qt. `config_kind` is
    the active slot's module configKind (`backend.modules`); pair/multi4/
    multi6 modules own their own two-level cell/pick menu's OK/Cancel
    entirely (they call close_gauge_menu() themselves only when they
    actually want to leave). `keep_open_requested` is whether the module
    called keep_gauge_menu_open() during this same button press (Nadzor's
    "okno" row: OK cycles windowSecs and stays open, one exception to the
    otherwise-universal "OK/Cancel closes" rule for single/none configKinds)."""
    if config_kind in _TWO_LEVEL_MENU_KINDS:
        return False
    if keep_open_requested:
        return False
    return button in ("OK", "Cancel")


def takeover_ok_consumes(level: int, has_flag_overlay: bool, takeover_pending: bool,
                          blocking_levels) -> bool:
    """Whether OK/Cancel should be consumed by main.Dashboard's
    "ack a still-pending takeover whose OverlayManager entry already
    auto-expired" fallback (task-9 fix round 2), pulled out of
    main.handle_button so it's unit testable without Qt.

    Only True when the takeover is actually the *visible top layer*: no
    flag overlay already up (that's handled by a separate branch before
    this one ever runs — belt-and-suspenders here), an inbox entry is
    actually `pending`, and `level` isn't one of `blocking_levels` — the
    caller passes every level where something else already owns the
    driver's attention and would otherwise have its first OK/Cancel
    silently swallowed: LEVEL_SECTION, LEVEL_GAUGE_MENU, and every legacy
    overlay level (Settings/sensor list/driver profile/driver messages/GPS
    map — those Loaders paint *above* Takeover as of fix round 1's z-order
    fix, so a driver in one of them can't even see why their press did
    nothing)."""
    if has_flag_overlay or not takeover_pending:
        return False
    return level not in blocking_levels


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
