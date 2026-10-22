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
