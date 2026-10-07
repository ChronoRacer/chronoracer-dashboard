"""
Tests for backend/tracks/format.py — the electra-track v1 JSON file: the
example from docs/koncepcja-menu-glownego.md, round trips, the limits and the
driver-facing errors for files that can't be used.
"""
import json
import math

import pytest

from backend.tracks.format import (FORMATS, MAX_CENTERLINE_POINTS, MAX_FILE_BYTES,
                                   ElectraTrackJson, TrackFormatError)
from backend.tracks.geo import LocalProjection, polyline_length
from backend.tracks.model import Gate, Track, TrackError

FMT = ElectraTrackJson()

# The example from the concept document (docs/koncepcja-menu-glownego.md).
CONCEPT_EXAMPLE = """{
  "format": "electra-track", "version": 1,
  "id": "poznan", "name": "Tor Poznań",
  "startFinish": { "a": [52.41700, 16.81050], "b": [52.41720, 16.81090] },
  "sectors": [ { "a": [52.42010, 16.81500], "b": [52.42030, 16.81540] },
               { "a": [52.41850, 16.80320], "b": [52.41880, 16.80350] } ],
  "centerline": [[52.41710, 16.81070], [52.41760, 16.81150]],
  "lengthM": 4083,
  "widthM": 12
}""".encode("utf-8")

SF = Gate((52.41700, 16.81050), (52.41720, 16.81090))
S1 = Gate((52.42010, 16.81500), (52.42030, 16.81540))
S2 = Gate((52.41850, 16.80320), (52.41880, 16.80350))


def _circle(n=60, radius_m=150.0, origin=(52.4171, 16.8107)):
    """A closed loop (last point = first) as lat/lon, 7 decimals."""
    proj = LocalProjection(origin)
    pts = []
    for i in range(n + 1):
        ang = 2 * math.pi * i / n
        lat, lon = proj.to_latlon((radius_m * math.cos(ang), radius_m * math.sin(ang)))
        pts.append((round(lat, 7), round(lon, 7)))
    return tuple(pts)


def _loop_length(points):
    proj = LocalProjection(points[0])
    return polyline_length([proj.to_xy(p) for p in points], closed=True)


def _doc(**overrides):
    doc = json.loads(CONCEPT_EXAMPLE)
    for key, value in overrides.items():
        if value is _DROP:
            doc.pop(key, None)
        else:
            doc[key] = value
    return json.dumps(doc).encode("utf-8")


_DROP = object()


def _full_track(**kw):
    base = dict(id="poznan", name="Tor Poznań", start_finish=SF, sectors=(S1, S2),
                centerline=_circle(), width_m=12.0, source="recorded",
                created_at=1791370000.25, notes="Zakręt 3: hamować przy 100 m — „ostrożnie”")
    base.update(kw)
    return Track(**base)


# ── decoding ────────────────────────────────────────────────────────────────

def test_concept_example_decodes():
    t = FMT.decode(CONCEPT_EXAMPLE)
    assert (t.id, t.name) == ("poznan", "Tor Poznań")
    assert t.start_finish == SF
    assert t.sectors == (S1, S2) and t.sector_count() == 3
    assert t.centerline == ((52.4171, 16.8107), (52.4176, 16.8115))
    assert t.width_m == 12.0
    assert t.source == "imported"                 # no "source" in the file
    assert (t.created_at, t.notes) == (0.0, "")


def test_length_is_recomputed_from_the_centerline():
    t = FMT.decode(CONCEPT_EXAMPLE)               # the file says 4083 m
    assert t.length_m == pytest.approx(_loop_length(t.centerline), abs=0.05)
    assert t.length_m != 4083
    loop = _full_track(centerline=_circle(radius_m=150.0))
    got = FMT.decode(FMT.encode(loop))
    assert got.length_m == pytest.approx(2 * math.pi * 150.0, rel=0.002)


def test_length_from_the_file_is_kept_without_a_centerline():
    t = FMT.decode(_doc(centerline=[]))
    assert t.centerline == () and t.length_m == 4083.0
    assert FMT.decode(_doc(centerline=_DROP, lengthM=_DROP)).length_m is None


def test_optional_fields_default_and_null_counts_as_missing():
    t = FMT.decode(_doc(id=_DROP, sectors=_DROP, centerline=_DROP, lengthM=None, widthM=None))
    assert t.id == "tor-poznan"                   # slug of the name
    assert t.sectors == () and t.centerline == ()
    assert t.length_m is None and t.width_m is None


def test_source_from_the_file_is_kept():
    assert FMT.decode(_doc(source="recorded")).source == "recorded"


def test_unknown_keys_are_ignored():
    t = FMT.decode(_doc(origin=[52.4, 16.8], corners=[{"name": "T1", "fromM": 320, "toM": 410}]))
    assert t.name == "Tor Poznań"


def test_utf8_bom_is_accepted():
    t = FMT.decode(b"\xef\xbb\xbf" + CONCEPT_EXAMPLE)
    assert t.name == "Tor Poznań"


# ── encoding and round trips ────────────────────────────────────────────────

def test_round_trip_keeps_every_field():
    original = _full_track()
    got = FMT.decode(FMT.encode(original))
    assert got.id == original.id and got.name == original.name
    assert got.start_finish == original.start_finish and got.sectors == original.sectors
    assert got.centerline == original.centerline
    assert got.width_m == 12.0 and got.source == "recorded"
    assert got.created_at == 1791370000.25 and got.notes == original.notes
    assert got.length_m == pytest.approx(_loop_length(original.centerline), abs=0.05)
    assert FMT.decode(FMT.encode(got)) == got     # stable after the first pass


def test_encode_of_decode_is_the_same_file():
    data = FMT.encode(_full_track())
    assert FMT.encode(FMT.decode(data)) == data
    as_written = json.loads(CONCEPT_EXAMPLE)
    again = json.loads(FMT.encode(FMT.decode(CONCEPT_EXAMPLE)))
    for key in ("format", "version", "id", "name", "startFinish", "sectors", "centerline", "widthM"):
        assert again[key] == as_written[key], key


def test_encoded_file_layout():
    doc = json.loads(FMT.encode(_full_track()).decode("utf-8"))
    assert list(doc)[:4] == ["format", "version", "id", "name"]
    assert doc["format"] == "electra-track" and doc["version"] == 1
    assert doc["startFinish"] == {"a": [52.417, 16.8105], "b": [52.4172, 16.8109]}
    assert doc["source"] == "recorded" and doc["createdAt"] == 1791370000.25
    assert "Tor Poznań" in FMT.encode(_full_track()).decode("utf-8")   # readable, not \u escapes


def test_coordinates_are_written_with_seven_decimals():
    t = _full_track(start_finish=Gate((52.123456789, 16.987654321), (52.1236, 16.9878)),
                    sectors=(), centerline=())
    doc = json.loads(FMT.encode(t))
    assert doc["startFinish"]["a"] == [52.1234568, 16.9876543]


def test_missing_optional_values_are_left_out():
    doc = json.loads(FMT.encode(_full_track(centerline=(), length_m=None, width_m=None)))
    assert "lengthM" not in doc and "widthM" not in doc


@pytest.mark.parametrize("kw", [
    {"name": "  "},
    {"centerline": ((52.4171, 16.8107),)},        # the reader refuses a one-point line
    {"width_m": -1.0},
    {"created_at": float("nan")},
])
def test_encode_refuses_what_decode_would_refuse(kw):
    with pytest.raises(TrackError):
        FMT.encode(_full_track(**kw))


# ── errors for files that can't be used ────────────────────────────────────

@pytest.mark.parametrize("data, words", [
    (_doc(name=_DROP), "nazwa"),
    (_doc(name=42), "nazwa"),
    (_doc(name="   "), "pusta"),
    (_doc(format="gpx-track"), "nie jest plikiem toru"),
    (_doc(format=_DROP), "nie jest plikiem toru"),
    (_doc(version=2), "nowsza wersja"),
    (_doc(version=_DROP), "wersj"),
    (_doc(version="1"), "wersj"),
    (_doc(version=0), "wersj"),
    (_doc(startFinish=_DROP), "start/meta"),
    (_doc(startFinish={"a": [52.417, 16.8105]}), "startFinish"),
    (_doc(startFinish={"a": [52.417], "b": [52.4172, 16.8109]}), "startFinish"),
    (_doc(startFinish={"a": ["52.417", 16.8105], "b": [52.4172, 16.8109]}), "startFinish"),
    (_doc(startFinish={"a": [True, 16.8105], "b": [52.4172, 16.8109]}), "startFinish"),
    (_doc(startFinish={"a": [52.417, 16.8105], "b": [52.417, 16.8105]}), "start/meta"),   # a == b
    (_doc(sectors=[{"a": [52.42010, 16.81500], "b": [52.42030, 16.81540]}] * 5), "5 sektorów"),
    (_doc(sectors={"a": [52.42010, 16.81500]}), "sectors"),
    (_doc(sectors=[{"a": [52.0, 16.0], "b": [52.0, 16.00001]}]), "sektora 1"),            # 0.7 m gate
    (_doc(centerline=[[52.4171, 16.8107]]), "co najmniej 2"),
    (_doc(centerline=[[52.4171, 16.8107], [95.0, 16.8]]), "linii środka"),
    (_doc(centerline="52.4,16.8"), "centerline"),
    (_doc(widthM=-3), "widthM"),
    (_doc(widthM="12"), "widthM"),
    (_doc(lengthM="długi", centerline=[]), "lengthM"),
    (_doc(createdAt="wczoraj"), "createdAt"),
    (_doc(notes=7), "notes"),
    (_doc(id=12), "id"),
])
def test_bad_files_raise_format_errors(data, words):
    with pytest.raises(TrackFormatError, match=words):
        FMT.decode(data)


def test_format_errors_are_track_errors():
    # Callers (the pendrive source, the import screen) catch TrackError for
    # everything a track can be refused for, file or model.
    with pytest.raises(TrackError):
        FMT.decode(_doc(name=_DROP))


def test_too_many_sector_gates_message():
    with pytest.raises(TrackFormatError, match="Najwyżej 5 sektorów"):
        FMT.decode(_doc(sectors=[{"a": [52.42010, 16.81500], "b": [52.42030, 16.81540]}] * 5))


def test_file_over_five_megabytes_is_refused():
    padding = " " * (MAX_FILE_BYTES + 1 - len(CONCEPT_EXAMPLE))
    data = CONCEPT_EXAMPLE[:-1] + padding.encode() + b"}"
    assert len(data) > MAX_FILE_BYTES
    with pytest.raises(TrackFormatError, match="za duży"):
        FMT.decode(data)
    assert FMT.decode(CONCEPT_EXAMPLE[:-1] + b" " * 1000 + b"}").name == "Tor Poznań"


def test_centerline_point_limit():
    ok = [[52.4 + i * 1e-6, 16.8] for i in range(MAX_CENTERLINE_POINTS)]
    assert len(FMT.decode(_doc(centerline=ok)).centerline) == MAX_CENTERLINE_POINTS
    with pytest.raises(TrackFormatError, match="20 000"):
        FMT.decode(_doc(centerline=ok + [[52.5, 16.8]]))


@pytest.mark.parametrize("data", [
    b"",
    b"not json at all",
    b"\x89PNG\r\n\x1a\n\x00\x00",
    CONCEPT_EXAMPLE.decode("utf-8").encode("utf-16"),           # UTF-16 with its BOM
    CONCEPT_EXAMPLE.decode("utf-8").encode("cp1250"),           # Windows Polish codepage
    b"[1, 2, 3]",
    b'{"format": "electra-track", "version": 1, "name": "x", "startFinish": NaN}',
    b'{"format": "electra-track", "version": 1, "name": "x",'
    b' "startFinish": {"a": [1e400, 16.0], "b": [52.0, 16.001]}}',
    b"[" * 100_000 + b"]" * 100_000,
])
def test_unreadable_bytes_raise_format_errors(data):
    with pytest.raises(TrackFormatError):
        FMT.decode(data)


# ── sniffing ────────────────────────────────────────────────────────────────

def test_can_decode_only_electra_track_files():
    assert FMT.can_decode(CONCEPT_EXAMPLE)
    assert FMT.can_decode(b"\xef\xbb\xbf" + CONCEPT_EXAMPLE)
    assert FMT.can_decode(_doc(version=2))         # ours, even if decode will refuse it
    assert not FMT.can_decode(_doc(format="geojson"))
    assert not FMT.can_decode(b'{"type": "FeatureCollection", "features": []}')
    assert not FMT.can_decode(b"not json")
    assert not FMT.can_decode(b"\x00\xff\xfe")
    assert not FMT.can_decode(b"[]")
    assert not FMT.can_decode(CONCEPT_EXAMPLE.decode("utf-8").encode("utf-16"))


def test_registered_formats():
    assert any(isinstance(f, ElectraTrackJson) for f in FORMATS)
    for f in FORMATS:
        assert f.name and f.extensions and all(e.startswith(".") for e in f.extensions)
    assert FMT.name == "electra-track v1" and FMT.extensions == (".json",)


def test_list_row_without_reading_the_centre_line():
    data = FMT.encode(_full_track())
    assert FMT.decode_info(data) == FMT.decode(data).info()
    info = FMT.decode_info(_doc(id=_DROP, sectors=_DROP, source=_DROP))
    assert (info.id, info.name, info.sector_count, info.source) == ("tor-poznan", "Tor Poznań", 1, "imported")
    with pytest.raises(TrackFormatError):
        FMT.decode_info(_doc(version=2))


def test_a_source_this_car_does_not_know_reads_as_imported():
    """A file exported by the server or the pit wall says where it came from
    in its own words; here it is simply an imported track (review 2026-10-07)."""
    import json
    from backend.tracks.format import ElectraTrackJson
    doc = {"format": "electra-track", "version": 1, "name": "Z serwera", "source": "server",
           "startFinish": {"a": [52.4, 16.8], "b": [52.4002, 16.8]}}
    assert ElectraTrackJson().decode(json.dumps(doc).encode()).source == "imported"
