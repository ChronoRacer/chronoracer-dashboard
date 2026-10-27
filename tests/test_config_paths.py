import os
import pathlib

import config

REPO = pathlib.Path(__file__).resolve().parents[1]


def test_state_dir_defaults_to_state_under_the_repo():
    assert config.STATE_DIR == "state"


def test_shipped_controls_policy_lives_in_config_dir():
    assert config.CONTROLS_POLICY_PATH == os.path.join("config", "controls_policy.json")
    assert (REPO / config.CONTROLS_POLICY_PATH).is_file()


def test_nothing_loose_in_repo_root_except_code_and_config():
    loose = {p.name for p in REPO.iterdir() if p.suffix == ".json" or ".json." in p.name}
    assert loose == set(), loose


def _config_reads(path):
    """Every `config.NAME` attribute read and every `getattr(config, NAME, default)` call in a file."""
    import ast
    tree = ast.parse(path.read_text())
    names, getattrs = set(), []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "config":
            names.add(node.attr)
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "getattr"
                and len(node.args) == 3 and isinstance(node.args[0], ast.Name) and node.args[0].id == "config"):
            getattrs.append(node.lineno)
    return names, getattrs


def test_every_setting_bootstrap_reads_exists_in_config():
    # One place for defaults: config.py declares every setting; the readers
    # use it directly instead of repeating a fallback in getattr(config, X, d).
    for rel in ("backend/app/bootstrap.py", "backend/viewmodels/race_info.py"):
        names, getattrs = _config_reads(REPO / rel)
        assert getattrs == [], f"{rel}: getattr(config, ...) at lines {getattrs}"
        missing = sorted(n for n in names if not hasattr(config, n))
        assert missing == [], f"{rel} reads settings config.py lacks: {missing}"
