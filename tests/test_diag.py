from backend.dash.diag import diag_rows
CAT = [{"key": "obd_rpm", "source": "obd", "status": "live", "category": "engine"},
       {"key": "obd_short_fuel_trim", "source": "obd", "status": "live", "category": "diagnostics"},
       {"key": "tire_pressure_fl", "source": "tpms", "status": "planned"}, {"key": "bay_temp", "source": "front", "status": "planned"},
       {"key": "diff_temp", "source": "rear", "status": "planned"}]

def rows(**kw):
    base = dict(values={"obd_rpm": 1.0, "obd_short_fuel_trim": 2.0}, stamps={"obd_rpm": 99.8, "obd_short_fuel_trim": 96.0}, now=100.0,
                catalog=CAT, gps_enabled=False, network_name="Orange", signal_strength=3, server_connected=True, outbox_depth=0)
    base.update(kw); return {r["name"]: r for r in diag_rows(**base)}

def test_obd_ok_with_count_and_age():
    r = rows()["OBD / CAN silnika"]; assert r["state"] == "ok" and r["detail"] == "2 kanały · 0.2 s temu"

def test_poll_row_uses_trim_age(): assert rows()["Poll diagnostyczny"]["detail"] == "co 12 s · 4 s temu"
def test_planned_nodes_off(): assert rows()["Moduł przedni"]["state"] == "off" and rows()["Moduł przedni"]["detail"] == "brak węzła CAN"
def test_tpms_never_seen_is_off(): assert rows()["TPMS 433 MHz"] == {"name": "TPMS 433 MHz", "state": "off", "detail": "brak czujnika"}
def test_tpms_stale_is_bad():
    r = rows(values={"tire_pressure_fl": 2.0, "obd_rpm": 1.0}, stamps={"tire_pressure_fl": 100 - 11*60, "obd_rpm": 99.9})["TPMS 433 MHz"]
    assert r["state"] == "bad" and r["detail"] == "brak ramki od 11 min"
def test_gps_disabled(): assert rows()["GPS"]["detail"] == "wyłączony w konfiguracji" and rows()["GPS"]["state"] == "off"
def test_network_and_link():
    assert rows()["Modem / Wi-Fi"]["detail"] == "Orange · 3 kreski"
    assert rows()["Łącze z boksem"]["detail"] == "outbox pusty" and rows(server_connected=False)["Łącze z boksem"]["state"] == "bad"
    assert rows(outbox_depth=12)["Łącze z boksem"]["detail"] == "outbox 12"
