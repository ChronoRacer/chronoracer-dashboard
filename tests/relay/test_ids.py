"""
The ids the car sends in Relay's start request. Relay accepts 1 to 12
characters: lowercase letters, digits, '-' and '_', the first one a letter or
a digit (chronoracer/relay/app/service.py). The race id is made from the
moment of the start, the driver id from the active driver profile's name.
"""
import re
import time

import pytest

from backend.relay.ids import driver_id_from, race_id_at

RELAY_ID = re.compile(r"^[a-z0-9]([a-z0-9_-]{0,11})$")     # Relay's rule, copied from its source


def at(month: int, day: int, hour: int, minute: int) -> float:
    """A local wall-clock moment in 2026."""
    return time.mktime((2026, month, day, hour, minute, 0, 0, 0, -1))


@pytest.mark.parametrize("moment, want", [
    (at(11, 24, 14, 5), "r1124-1405"),
    (at(1, 2, 3, 4), "r0102-0304"),          # leading zeros stay: the id is always 10 characters
    (at(12, 31, 23, 59), "r1231-2359"),
])
def test_race_id_is_the_local_date_and_time_of_the_start(moment, want):
    assert race_id_at(moment) == want
    assert RELAY_ID.fullmatch(want)


@pytest.mark.parametrize("name, want", [
    ("Szymon", "szymon"),
    ("Default", "default"),
    ("Miłosz", "milosz"),                     # Polish letters lose their marks
    ("Żółć Ąę", "zolc-ae"),
    ("José", "jose"),                         # and so do other accents
    ("Jan Kowalski", "jan-kowalski"),         # a space becomes a dash; exactly 12 characters
    ("R2_D2", "r2_d2"),
    ("  -- Ania!", "ania"),                   # nothing but letters and digits at either end
    ("Aleksandra Nowak-Kowalska", "aleksandra-n"),     # cut to 12
    ("Maksymilian Nowak", "maksymilian"),     # the cut must not leave a dash at the end
    ("!!!", "driver"),                        # nothing usable in the name
    ("", "driver"),
])
def test_driver_id_is_the_profile_name_in_relays_alphabet(name, want):
    assert driver_id_from(name) == want
    assert RELAY_ID.fullmatch(want)
