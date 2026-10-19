from backend.dash.diag import diag_rows
CAT = [{"key": "rpm", "source": "obd", "status": "live", "category": "engine"},
       {"key": "fuel_trim_short", "source": "obd", "status": "live", "category": "diagnostics"},
       {"key": "tire_pressure_fl", "source": "tpms", "status": "planned"}, {"key": "bay_temperature", "source": "front", "status": "planned"},
       {"key": "diff_temperature", "source": "rear", "status": "planned"}]

LINK = {"running": True, "healthy": True, "batches": 40, "readings": 300, "skipped": 0,
        "dropped": 0, "delivery_errors": 0}


def rows(**kw):
    base = dict(values={"rpm": 1.0, "fuel_trim_short": 2.0}, stamps={"rpm": 99.8, "fuel_trim_short": 96.0}, now=100.0,
                catalog=CAT, gps_enabled=False, network_name="Orange", signal_strength=3, link=LINK)
    base.update(kw); return {r["name"]: r for r in diag_rows(**base)}

def test_obd_ok_with_count_and_age():
    r = rows()["OBD / CAN silnika"]; assert r["state"] == "ok" and r["detail"] == "2 kanały · 0.2 s temu"

def test_poll_row_uses_trim_age(): assert rows()["Poll diagnostyczny"]["detail"] == "co 12 s · 4 s temu"
def test_planned_nodes_off(): assert rows()["Moduł przedni"]["state"] == "off" and rows()["Moduł przedni"]["detail"] == "brak węzła CAN"
def test_tpms_never_seen_is_off(): assert rows()["TPMS 433 MHz"] == {"name": "TPMS 433 MHz", "state": "off", "detail": "brak czujnika"}
def test_tpms_stale_is_bad():
    r = rows(values={"tire_pressure_fl": 2.0, "rpm": 1.0}, stamps={"tire_pressure_fl": 100 - 11*60, "rpm": 99.9})["TPMS 433 MHz"]
    assert r["state"] == "bad" and r["detail"] == "brak ramki od 11 min"
def test_gps_disabled(): assert rows()["GPS"]["detail"] == "wyłączony w konfiguracji" and rows()["GPS"]["state"] == "off"
def test_network_and_link():
    assert rows()["Modem / Wi-Fi"]["detail"] == "Orange · 3 kreski"
    assert rows()["Łącze z boksem"] == {"name": "Łącze z boksem", "state": "ok", "detail": "40 paczek"}
    assert rows(link=None)["Łącze z boksem"] == {"name": "Łącze z boksem", "state": "off", "detail": "Kafka wyłączona"}
    bad = rows(link={**LINK, "healthy": False, "dropped": 2, "delivery_errors": 1})["Łącze z boksem"]
    assert bad["state"] == "bad" and bad["detail"] == "40 paczek, 3 błędów"
