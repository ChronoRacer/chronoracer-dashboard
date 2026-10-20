from backend.timing.parse import parse_lap_seconds, parse_signed_seconds


def test_lap_seconds_accepts_number_and_clock_strings():
    assert parse_lap_seconds(61.5) == 61.5
    assert parse_lap_seconds("1:01.5") == 61.5
    # "H:MM:SS" is not supported by the current parser (only "M:SS.t").
    assert parse_lap_seconds("1:00:00") is None
    assert parse_lap_seconds("abc") is None


def test_signed_seconds_honours_the_sign():
    assert parse_signed_seconds("-0:30") == -30.0
    assert parse_signed_seconds("+15") == 15.0
    assert parse_signed_seconds(None) is None
