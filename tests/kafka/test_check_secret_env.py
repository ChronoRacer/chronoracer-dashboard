"""tools/check_secret.py finds CAR_SA_KEY in .env, as start-dashboard.sh does."""
import os

from tools.check_secret import load_env


def test_env_file_fills_missing_variables(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "environ", {})
    env = tmp_path / ".env"
    env.write_text("# komentarz\n\nCAR_SA_KEY=/home/alpaca/.config/chronoracer/car-sa.json\n"
                   "# KAFKA_ENABLED=1\n", encoding="utf-8")
    load_env(env)
    assert os.environ == {"CAR_SA_KEY": "/home/alpaca/.config/chronoracer/car-sa.json"}


def test_environment_wins_over_env_file(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "environ", {"CAR_SA_KEY": "/from/environment.json"})
    env = tmp_path / ".env"
    env.write_text("CAR_SA_KEY=/from/env-file.json\n", encoding="utf-8")
    load_env(env)
    assert os.environ["CAR_SA_KEY"] == "/from/environment.json"


def test_quotes_and_export_as_the_shell_reads_them(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "environ", {})
    env = tmp_path / ".env"
    env.write_text('export CAR_SA_KEY="/a b/car-sa.json"\n', encoding="utf-8")
    load_env(env)
    assert os.environ["CAR_SA_KEY"] == "/a b/car-sa.json"


def test_missing_env_file_is_no_error(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "environ", {})
    load_env(tmp_path / "nie-ma.env")
    assert os.environ == {}
