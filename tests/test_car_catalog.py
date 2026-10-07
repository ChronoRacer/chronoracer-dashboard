import json
import pathlib

import pytest

from backend.app.restart import ExecRestarter
from backend.cars.catalog import CarCatalog
from backend.cars.selection import JsonCarSelection, resolve_car

REPO = pathlib.Path(__file__).resolve().parents[1]


def _cars(tmp_path, **files):
    d = tmp_path / "cars"
    d.mkdir()
    for name, content in files.items():
        (d / f"{name}.json").write_text(content if isinstance(content, str) else json.dumps(content))
    return CarCatalog(str(tmp_path))


def test_catalog_lists_sorted_skips_broken_and_hidden(tmp_path):
    cat = _cars(tmp_path,
                corolla={"name": "Toyota Corolla", "sources": [{"type": "toyota_poll"}, {"type": "racebox"}]},
                mx5={"name": "Mazda MX-5", "sources": [{"type": "racebox"}]},
                sim={"name": "Symulator", "hidden": True, "sources": [{"type": "sim"}]},
                broken="{not json")
    names = [c.name for c in cat.list()]
    assert names == ["Mazda MX-5", "Toyota Corolla"]
    assert [c.id for c in cat.list(include_hidden=True)] == ["mx5", "sim", "corolla"]
    corolla = cat.get("corolla")
    assert corolla.sources == ("toyota_poll", "racebox")
    assert corolla.source_labels() == ["OBD (vLinker)", "GPS RaceBox"]
    assert cat.get("sim").hidden and cat.get("broken") is None and cat.get("nope") is None
    assert cat.get("../etc/passwd") is None


def test_repo_cars():
    cat = CarCatalog(str(REPO))
    ids = [c.id for c in cat.list()]
    assert "corolla_hev" in ids and "sim" not in ids
    assert cat.get("sim").sources == ("sim",)


def test_selection_round_trip_and_bad_file(tmp_path):
    sel = JsonCarSelection(str(tmp_path / "car_selection.json"))
    assert sel.load() is None
    sel.save("mx5")
    assert sel.load() == "mx5"
    assert not (tmp_path / "car_selection.json.tmp").exists()
    (tmp_path / "car_selection.json").write_text("[1, 2")
    assert sel.load() is None
    (tmp_path / "car_selection.json").write_text('{"car": 5}')
    assert sel.load() is None


@pytest.mark.parametrize("env, stored, expected", [
    ("mx5", "corolla", "mx5"),          # operator override wins
    (None, "mx5", "mx5"),               # the driver's remembered choice
    ("ghost", "mx5", "mx5"),            # an unknown name is skipped
    (None, "ghost", "corolla"),         # …down to the default
    ("", None, "corolla"),
])
def test_resolve_car(tmp_path, env, stored, expected):
    cat = _cars(tmp_path, corolla={"name": "C"}, mx5={"name": "M"})
    assert resolve_car(env, stored, "corolla", cat) == expected


def test_exec_restarter_cleans_up_first_and_keeps_interpreter_options():
    calls = []
    r = ExecRestarter(lambda: calls.append("cleanup"),
                      execv=lambda exe, args: calls.append(("execv", exe, args)),
                      executable="/v/bin/python", args=["-u", "main.py"])
    r.restart()
    assert calls == ["cleanup", ("execv", "/v/bin/python", ["/v/bin/python", "-u", "main.py"])]


def test_exec_restarter_defaults_to_how_this_process_was_started():
    import sys
    r = ExecRestarter(lambda: None, execv=lambda exe, args: None)
    assert r.command() == [sys.executable] + list(sys.orig_argv[1:])


def test_exec_restarter_survives_a_failing_cleanup():
    calls = []

    def bad():
        raise RuntimeError("ble stuck")

    ExecRestarter(bad, execv=lambda exe, args: calls.append(args), executable="py",
                  args=["main.py"]).restart()
    assert calls == [["py", "main.py"]]


@pytest.mark.parametrize("source, role", [("racebox", "gps"), ("sim", "sim"), ("toyota_poll", "car"),
                                          ("tpms_rtl433", "car"), ("obdlink_ble", "car")])
def test_source_role_new_types_count_as_car_data(source, role):
    """One place says what a source type delivers: the car screen's status
    and the menu's "car talks" flag both read it; a type added later is the
    car's own data unless said otherwise."""
    from backend.cars.catalog import source_role
    assert source_role(source) == role
