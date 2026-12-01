"""
Tests for backend/app/options.py — the launch options Ustawienia › Opcje
aplikacji changes: saved in state/app_options.json, shown as waiting for a
restart when they differ from what this run uses, and locked when the
environment (.env, a launcher flag) sets them, since that wins.
"""
import json

import pytest

from backend.app.options import OPTIONS, StateOptions

RUNNING = {"DRIVE_STORE_ENABLED": False, "KAFKA_ENABLED": False, "KAFKA_EVENTS_ENABLED": True,
           "RACEBOX_ENABLED": True, "KAFKA_FLUSH_INTERVAL": 0.5, "OPERATOR_MESSAGE_MAX_LATE_S": 10.0}


class Restarter:
    def __init__(self):
        self.calls = 0

    def restart(self):
        self.calls += 1


def make(path, environ=None):
    restarter = Restarter()
    return StateOptions(str(path), RUNNING, restarter, environ={} if environ is None else environ), restarter


def by_key(options):
    return {o.key: o for o in options.options()}


def test_the_options_on_the_onboard_computer():
    assert [(o.key, o.label) for o in OPTIONS] == [
        ("DRIVE_STORE_ENABLED", "Zapis danych z czujników"),
        ("KAFKA_ENABLED", "Wysyłka do Chronoracer"),
        ("KAFKA_EVENTS_ENABLED", "Flagi i komunikaty operatora"),
        ("RACEBOX_ENABLED", "GPS RaceBox"),
        ("KAFKA_FLUSH_INTERVAL", "Wysyłka do Chronoracer co"),
        ("OPERATOR_MESSAGE_MAX_LATE_S", "Komunikat operatora spóźniony do")]


def test_without_a_file_every_option_is_what_this_run_uses(tmp_path):
    options, _ = make(tmp_path / "app_options.json")
    o = by_key(options)
    assert [(x.value, x.value_text, x.pending, x.locked) for x in o.values()] == [
        ("0", "wył.", False, False), ("0", "wył.", False, False), ("1", "wł.", False, False),
        ("1", "wł.", False, False), ("0.5", "0,5 s", False, False), ("10", "10 s", False, False)]
    assert o["DRIVE_STORE_ENABLED"].is_switch and not o["KAFKA_FLUSH_INTERVAL"].is_switch
    assert o["KAFKA_FLUSH_INTERVAL"].choices == (("0.25", "0,25 s"), ("0.5", "0,5 s"), ("1", "1 s"), ("2", "2 s"))
    assert o["OPERATOR_MESSAGE_MAX_LATE_S"].choices == (("5", "5 s"), ("10", "10 s"), ("30", "30 s"), ("60", "60 s"))


def test_a_saved_value_is_the_next_start_and_waits_until_then(tmp_path):
    path = tmp_path / "app_options.json"
    options, _ = make(path)
    options.set("DRIVE_STORE_ENABLED", "1")
    options.set("KAFKA_FLUSH_INTERVAL", "2")
    assert json.loads(path.read_text(encoding="utf-8")) == {"DRIVE_STORE_ENABLED": "1", "KAFKA_FLUSH_INTERVAL": "2"}
    o = by_key(options)
    assert (o["DRIVE_STORE_ENABLED"].value_text, o["DRIVE_STORE_ENABLED"].pending) == ("wł.", True)
    assert (o["KAFKA_FLUSH_INTERVAL"].value_text, o["KAFKA_FLUSH_INTERVAL"].pending) == ("2 s", True)
    options.set("DRIVE_STORE_ENABLED", "0")                  # back to what runs: nothing waits
    assert by_key(options)["DRIVE_STORE_ENABLED"].pending is False
    assert sorted(p.name for p in tmp_path.iterdir()) == ["app_options.json"]


def test_numbers_compare_as_numbers(tmp_path):
    path = tmp_path / "app_options.json"
    path.write_text(json.dumps({"KAFKA_FLUSH_INTERVAL": "0.50", "OPERATOR_MESSAGE_MAX_LATE_S": "15"}), encoding="utf-8")
    o = by_key(make(path)[0])
    assert (o["KAFKA_FLUSH_INTERVAL"].value_text, o["KAFKA_FLUSH_INTERVAL"].pending) == ("0,5 s", False)
    assert (o["OPERATOR_MESSAGE_MAX_LATE_S"].value_text, o["OPERATOR_MESSAGE_MAX_LATE_S"].pending) == ("15 s", True)


def test_an_option_set_in_the_environment_is_locked_to_it(tmp_path):
    """.env or --kafka wins over the saved value, now and at the next start."""
    path = tmp_path / "app_options.json"
    path.write_text(json.dumps({"KAFKA_ENABLED": "0"}), encoding="utf-8")
    options, _ = make(path, environ={"KAFKA_ENABLED": "1"})
    o = by_key(options)["KAFKA_ENABLED"]
    assert (o.value, o.value_text, o.locked, o.pending) == ("1", "wł.", True, False)
    with pytest.raises(ValueError):
        options.set("KAFKA_ENABLED", "0")


def test_a_broken_file_reads_as_none_and_is_replaced_by_the_next_save(tmp_path):
    path = tmp_path / "app_options.json"
    path.write_text("{to nie json", encoding="utf-8")
    options, _ = make(path)
    assert not any(o.pending for o in options.options())
    options.set("RACEBOX_ENABLED", "0")
    assert json.loads(path.read_text(encoding="utf-8")) == {"RACEBOX_ENABLED": "0"}


def test_only_known_options_and_their_values_are_saved(tmp_path):
    options, _ = make(tmp_path / "app_options.json")
    with pytest.raises(ValueError):
        options.set("OKTA_CLIENT_SECRET", "x")
    with pytest.raises(ValueError):
        options.set("KAFKA_FLUSH_INTERVAL", "7")
    assert not (tmp_path / "app_options.json").exists()


def test_a_file_that_cannot_be_written_is_an_oserror(tmp_path):
    options, _ = make(tmp_path / "nie-ma" / "app_options.json")
    with pytest.raises(OSError):
        options.set("KAFKA_ENABLED", "1")


def test_restart_restarts(tmp_path):
    options, restarter = make(tmp_path / "app_options.json")
    options.restart()
    assert restarter.calls == 1


def test_the_launcher_sets_kafka_only_when_told():
    """start-dashboard.sh used to export KAFKA_ENABLED=0 when nothing set it,
    which would lock the option in the menu: the environment wins."""
    import pathlib
    script = (pathlib.Path(__file__).resolve().parents[2] / "start-dashboard.sh").read_text(encoding="utf-8")
    assert 'KAFKA_ENABLED="${KAFKA_ENABLED:-0}"' not in script
    assert '[ -n "${KAFKA_ENABLED:-}" ] && export KAFKA_ENABLED' in script
