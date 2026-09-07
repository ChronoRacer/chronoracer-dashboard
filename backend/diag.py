"""diag.py — one-line health rows for the Konsola diagnostics panel: is each
data source alive, and how stale is it. Pure function of the current sensor
snapshot (StateStore values/timestamps), the sensor catalog and a handful of
link-status scalars — no Qt, so it's unit testable head-on.
"""

# OBD PIDs that aren't on the NC's broadcast CAN frames and can only be read
# by an explicit request/response poll in the sniffer's spare slot (see
# sensor_catalog.py's "diagnostics" category) — much slower cadence than the
# rest of the OBD channels, so they get their own freshness row.
_POLL_KEYS = frozenset({
    "obd_short_fuel_trim", "obd_long_fuel_trim", "obd_fuel_status",
    "obd_lambda_cmd", "obd_lambda_o2", "obd_o2_current",
    "obd_map", "obd_baro", "obd_timing_adv", "obd_module_voltage",
})


def _plural(n: int, one: str, few: str, many: str) -> str:
    """Polish plural: 1 -> one, 2-4 -> few (except x12-x14), else -> many."""
    if n == 1:
        return one
    last = n % 10
    last_two = n % 100
    if last in (2, 3, 4) and not (10 <= last_two <= 20):
        return few
    return many


def _fmt_age(age: float) -> str:
    """"0.2 s" / "4 s" / "6 min" — sub-second gets one decimal, else whole
    seconds under a minute, else whole minutes."""
    age = max(age, 0.0)
    if age < 1.0:
        return f"{age:.1f} s"
    if age < 60.0:
        return f"{round(age)} s"
    return f"{round(age / 60.0)} min"


def _obd_row(values, stamps, now, catalog) -> dict:
    keys = [c["key"] for c in catalog if c.get("source") == "obd"]
    if not keys:
        return {"name": "OBD / CAN silnika", "state": "off", "detail": "brak węzła CAN"}
    present = [k for k in keys if k in values]
    if not present:
        return {"name": "OBD / CAN silnika", "state": "bad", "detail": "brak danych z CAN"}
    age = min(now - stamps.get(k, 0.0) for k in present)
    word = _plural(len(present), "kanał", "kanały", "kanałów")
    return {"name": "OBD / CAN silnika", "state": "ok", "detail": f"{len(present)} {word} · {_fmt_age(age)} temu"}


def _poll_row(values, stamps, now) -> dict:
    present = [k for k in _POLL_KEYS if k in values]
    if not present:
        return {"name": "Poll diagnostyczny", "state": "off", "detail": "brak danych pollingu"}
    age = min(now - stamps.get(k, 0.0) for k in present)
    return {"name": "Poll diagnostyczny", "state": "ok", "detail": f"co 12 s · {_fmt_age(age)} temu"}


def _module_row(name, source, values, stamps, now, catalog) -> dict:
    entries = [c for c in catalog if c.get("source") == source]
    if not entries or not any(c.get("status") == "live" for c in entries):
        return {"name": name, "state": "off", "detail": "brak węzła CAN"}
    present = [c["key"] for c in entries if c["key"] in values]
    if not present:
        return {"name": name, "state": "bad", "detail": "brak danych"}
    age = min(now - stamps.get(k, 0.0) for k in present)
    return {"name": name, "state": "ok", "detail": f"{_fmt_age(age)} temu"}


def _tpms_row(values, stamps, now, catalog, stale_secs) -> dict:
    keys = [c["key"] for c in catalog if c.get("source") == "tpms"]
    present = [k for k in keys if k in values and k in stamps]
    if not present:
        return {"name": "TPMS 433 MHz", "state": "off", "detail": "brak czujnika"}
    age = min(now - stamps[k] for k in present)
    if age > stale_secs:
        # Lost for so long it's effectively the same as never having a sensor.
        return {"name": "TPMS 433 MHz", "state": "off", "detail": "brak czujnika"}
    if age > stale_secs / 2:
        return {"name": "TPMS 433 MHz", "state": "bad", "detail": f"brak ramki od {_fmt_age(age)}"}
    return {"name": "TPMS 433 MHz", "state": "ok", "detail": f"ramka {_fmt_age(age)} temu"}


def _gps_row(values, stamps, now, catalog, gps_enabled) -> dict:
    if not gps_enabled:
        return {"name": "GPS", "state": "off", "detail": "wyłączony w konfiguracji"}
    keys = [c["key"] for c in catalog if c.get("source") == "main" and c.get("category") == "gps"]
    present = [k for k in keys if k in values]
    if not present:
        return {"name": "GPS", "state": "bad", "detail": "brak sygnału GPS"}
    age = min(now - stamps.get(k, 0.0) for k in present)
    return {"name": "GPS", "state": "ok", "detail": f"fix · {_fmt_age(age)} temu"}


def _modem_row(network_name, signal_strength) -> dict:
    if not network_name:
        return {"name": "Modem / Wi-Fi", "state": "off", "detail": "brak sieci"}
    bars = max(int(signal_strength or 0), 0)
    word = _plural(bars, "kreska", "kreski", "kresek")
    state = "ok" if bars > 0 else "bad"
    return {"name": "Modem / Wi-Fi", "state": state, "detail": f"{network_name} · {bars} {word}"}


def _link_row(server_connected, outbox_depth) -> dict:
    state = "ok" if server_connected else "bad"
    detail = "outbox pusty" if outbox_depth == 0 else f"outbox {outbox_depth}"
    return {"name": "Łącze z boksem", "state": state, "detail": detail}


def diag_rows(*, values, stamps, now, catalog, gps_enabled, network_name, signal_strength,
              server_connected, outbox_depth, tpms_stale_secs=600.0) -> list[dict]:
    """[{"name","state":"ok|off|bad","detail"}] — one row per data source, in
    display order: engine CAN, the slow diagnostic-PID poll, the two private-CAN
    body nodes, TPMS, GPS, the cellular/Wi-Fi link, and the pit-wall MQTT link."""
    return [
        _obd_row(values, stamps, now, catalog),
        _poll_row(values, stamps, now),
        _module_row("Moduł przedni", "front", values, stamps, now, catalog),
        _module_row("Moduł tylny", "rear", values, stamps, now, catalog),
        _tpms_row(values, stamps, now, catalog, tpms_stale_secs),
        _gps_row(values, stamps, now, catalog, gps_enabled),
        _modem_row(network_name, signal_strength),
        _link_row(server_connected, outbox_depth),
    ]
