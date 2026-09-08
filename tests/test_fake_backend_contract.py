import re, pathlib
import main
from tools.fake_backend import DASHBOARD_API, ADMIN_API, FakeDashboard, FakeAdmin, load_scenario


def test_every_fake_name_exists_on_real_dashboard():
    missing = [n for n in DASHBOARD_API if not hasattr(main.Dashboard, n)]
    assert missing == []


def test_every_fake_name_exists_on_real_admin():
    assert [n for n in ADMIN_API if not hasattr(main.AdminBackend, n)] == []


def test_console_qml_only_uses_declared_api():
    root = pathlib.Path("car/console")
    used_d, used_a = set(), set()
    for f in root.rglob("*.qml") if root.exists() else []:
        t = f.read_text()
        used_d |= set(re.findall(r"\bdashboard\.([A-Za-z_]\w*)", t)); used_a |= set(re.findall(r"\badmin\.([A-Za-z_]\w*)", t))
    assert used_d - set(DASHBOARD_API) == set() and used_a - ADMIN_API == set()


def test_fake_dashboard_serves_scenario(qapp):
    d, a = load_scenario("docs/design/scenarios/drift.json")
    assert d.property("verdictLevel") == "watch" and d.sensorValuesByKey()["obd_coolant_temp"] == 104
    assert a.property("raceRemaining") > 0 and d.thresholdFor("obd_coolant_temp")["alarm"] == 111


def test_fake_button_pressed_signal_carries_the_button_name(qapp):
    # task-8 fix round 3: dev harnesses (e.g. dev/NadzorOknoHarness.qml)
    # drive a module's Connections{onButtonPressed} handler directly via
    # `dashboard.buttonPressed("OK")` — a no-arg fake signal (the generic
    # default every other "signal" DASHBOARD_API entry gets, correctly)
    # would silently drop that argument instead of delivering it.
    d, _ = load_scenario("docs/design/scenarios/drift.json")
    received = []
    d.buttonPressed.connect(lambda btn: received.append(btn))
    d.buttonPressed.emit("OK")
    assert received == ["OK"]
