import pytest

from backend.tracks.model import (MAX_SECTORS, Gate, Track, TrackError, name_sort_key, slugify)

SF = Gate((52.41700, 16.81050), (52.41720, 16.81090))          # ~35 m


def _track(**kw):
    base = dict(id="poznan", name="Tor Poznań", start_finish=SF)
    base.update(kw)
    return Track(**base)


def test_slugify():
    assert slugify("Tor Poznań") == "tor-poznan"
    assert slugify("Łódź — kartodrom #2") == "lodz-kartodrom-2"
    assert slugify("   ") == "tor"
    assert len(slugify("x" * 100)) <= 40


def test_polish_sort_order():
    names = ["Modlin", "Łódź", "Lublin", "Tor 2", "Tora"]
    assert sorted(names, key=name_sort_key) == ["Lublin", "Łódź", "Modlin", "Tor 2", "Tora"]


def test_sector_count_and_info():
    t = _track(sectors=(SF, SF), length_m=4083.0)
    assert t.sector_count() == 3
    info = t.info()
    assert (info.id, info.name, info.sector_count, info.length_m) == ("poznan", "Tor Poznań", 3, 4083.0)


def test_valid_track_passes():
    _track(sectors=(SF,) * (MAX_SECTORS - 1)).validate()


@pytest.mark.parametrize("kw, words", [
    ({"name": "   "}, "pusta"),
    ({"name": "x" * 41}, "40"),
    ({"sectors": (SF,) * MAX_SECTORS}, "5 sektorów"),
    ({"start_finish": Gate((52.0, 16.0), (52.0, 16.0))}, "start/meta"),          # a == b
    ({"start_finish": Gate((52.0, 16.0), (52.0, 16.00001))}, "start/meta"),      # < 3 m
    ({"start_finish": Gate((52.0, 16.0), (52.0, 16.01))}, "start/meta"),         # ~685 m
    ({"centerline": ((52.0, 16.0), (95.0, 16.0))}, "linii środka"),
    ({"source": "magic"}, "źródło"),
    ({"id": ""}, "identyfikatora"),
])
def test_invalid_tracks(kw, words):
    with pytest.raises(TrackError, match=words):
        _track(**kw).validate()
