"""
The server race as bootstrap.run() builds it: the car's config and the real driver
profiles. The driver id of a start is the profile active at that moment —
the driver may switch profiles in Ustawienia after the app has started.
"""
import types

from backend.app.wiring import build_server_race
from backend.dash.driver_manager import DriverManager


def _cfg(**over):
    base = dict(RELAY_URL="https://relay.example", KAFKA_OAUTH_CLIENT_ID="car-app",
                KAFKA_OAUTH_TOKEN_URL="https://auth.example/oauth/token", KAFKA_OAUTH_AUDIENCE="https://api.example",
                KAFKA_OAUTH_CLIENT_SECRET="from-env", CAR_SA_KEY="", GCP_PROJECT="chronoracer",
                OKTA_SECRET_NAME="chronoracer-okta-oauth")
    base.update(over)
    return types.SimpleNamespace(**base)


def test_the_driver_id_follows_the_profile_that_is_active_when_asked(tmp_path):
    drivers = DriverManager(path=str(tmp_path / "driver_profiles.json"))
    race = build_server_race(_cfg(), drivers)
    assert race.plan()[1] == "default"
    assert drivers.create_driver("Miłosz") and drivers.switch_profile_immediate("Miłosz")
    assert race.plan()[1] == "milosz"


def test_no_way_to_log_in_means_no_server_race(tmp_path):
    drivers = DriverManager(path=str(tmp_path / "driver_profiles.json"))
    assert build_server_race(_cfg(KAFKA_OAUTH_CLIENT_SECRET=""), drivers) is None
