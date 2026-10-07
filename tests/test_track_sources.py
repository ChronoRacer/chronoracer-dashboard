"""
Tests for backend/tracks/sources.py — tracks on a pendrive: finding the
tracks/ folder whatever its case, skipping files that can't be read (and
saying how many), loading one as an imported track, and finding mounted
media without touching the real /media.
"""
import os

import pytest

from backend.tracks.format import ElectraTrackJson, MAX_FILE_BYTES
from backend.tracks.model import Gate, Track, TrackError
from backend.tracks.sources import RemovableMedia, UsbTrackSource, default_media_bases, skipped_status

FMT = ElectraTrackJson()
SF = Gate((52.41700, 16.81050), (52.41720, 16.81090))
S1 = Gate((52.42010, 16.81500), (52.42030, 16.81540))


class FakeMounts:
    def __init__(self, *roots):
        self._roots = [str(r) for r in roots]

    def roots(self):
        return list(self._roots)


class BrokenMounts:
    def roots(self):
        raise OSError("udisks went away")


def _write_track(folder, filename, name, **kw):
    folder.mkdir(parents=True, exist_ok=True)
    track = Track(id=kw.pop("id", name.lower()), name=name, start_finish=SF, **kw)
    path = folder / filename
    path.write_bytes(FMT.encode(track))
    return str(path)


@pytest.fixture
def stick(tmp_path):
    root = tmp_path / "PENDRIVE"
    root.mkdir()
    return root


def test_no_pendrive():
    src = UsbTrackSource(FakeMounts())
    assert src.available() == []
    assert src.status() == "Brak pendrive’a"
    assert src.label == "Pendrive"


def test_pendrive_without_the_folder(stick):
    (stick / "zdjecia").mkdir()
    (stick / "tracks.json").write_bytes(b"{}")                   # a file named like it isn't the folder
    src = UsbTrackSource(FakeMounts(stick))
    assert src.available() == []
    assert src.status() == "Na pendrivie nie ma katalogu tracks/"


@pytest.mark.parametrize("folder", ["tracks", "TRACKS", "Tracks"])
def test_folder_name_in_any_case(stick, folder):
    _write_track(stick / folder, "poznan.json", "Poznań")
    src = UsbTrackSource(FakeMounts(stick))
    assert [i.name for i in src.available()] == ["Poznań"]
    assert src.status() == ""


def test_empty_folder(stick):
    (stick / "tracks").mkdir()
    (stick / "tracks" / "czytaj.txt").write_text("tu wrzuć pliki torów")
    src = UsbTrackSource(FakeMounts(stick))
    assert src.available() == []
    assert src.status() == "Brak plików torów w tracks/"


def test_good_damaged_and_foreign_files(stick):
    folder = stick / "tracks"
    good1 = _write_track(folder, "poznan.json", "Poznań", sectors=(S1,))
    good2 = _write_track(folder, "MODLIN.JSON", "Modlin")         # FAT upper-case name
    (folder / "zepsuty.json").write_bytes(b'{"format": "electra-track", "version": 1')
    (folder / "notatki.txt").write_text('{"format": "electra-track"}')
    src = UsbTrackSource(FakeMounts(stick))
    infos = src.available()
    assert [(i.name, i.id, i.sector_count, i.source) for i in infos] == \
        [("Modlin", good2, 1, "imported"), ("Poznań", good1, 2, "imported")]
    assert src.status() == "Pominięto 1 plik, którego nie da się odczytać"


def test_files_that_are_not_track_files_count_as_skipped(stick):
    folder = stick / "tracks"
    _write_track(folder, "poznan.json", "Poznań")
    (folder / "geo.json").write_text('{"type": "FeatureCollection", "features": []}')
    (folder / "nowszy.json").write_bytes(FMT.encode(Track(id="x", name="X", start_finish=SF))
                                         .replace(b'"version":1', b'"version":2'))
    src = UsbTrackSource(FakeMounts(stick))
    assert [i.name for i in src.available()] == ["Poznań"]
    assert src.status() == "Pominięto 2 pliki, których nie da się odczytać"


def test_a_file_over_the_size_limit_is_skipped(stick):
    folder = stick / "tracks"
    _write_track(folder, "poznan.json", "Poznań")
    big = FMT.encode(Track(id="duzy", name="Duży", start_finish=SF))
    (folder / "duzy.json").write_bytes(big[:-1] + b" " * (6 * 1024 * 1024) + b"}")
    assert os.path.getsize(folder / "duzy.json") > MAX_FILE_BYTES
    src = UsbTrackSource(FakeMounts(stick))
    assert [i.name for i in src.available()] == ["Poznań"]
    assert src.status() == "Pominięto 1 plik, którego nie da się odczytać"


def test_only_unreadable_files(stick):
    folder = stick / "tracks"
    folder.mkdir()
    for i in range(5):
        (folder / f"zly{i}.json").write_bytes(b"\x00\x01")
    src = UsbTrackSource(FakeMounts(stick))
    assert src.available() == []
    assert src.status() == "Pominięto 5 plików, których nie da się odczytać"


def test_hidden_files_and_subfolders_are_ignored(stick):
    folder = stick / "tracks"
    _write_track(folder, "poznan.json", "Poznań")
    (folder / "._poznan.json").write_bytes(b"\x00\x05\x16\x07 macOS resource fork")
    _write_track(folder / "stare", "modlin.json", "Modlin")
    src = UsbTrackSource(FakeMounts(stick))
    assert [i.name for i in src.available()] == ["Poznań"]
    assert src.status() == ""


def test_two_pendrives(tmp_path):
    a, b, c = tmp_path / "a", tmp_path / "b", tmp_path / "c"
    _write_track(a / "tracks", "poznan.json", "Poznań")
    _write_track(b / "Tracks", "modlin.json", "Modlin")
    c.mkdir()                                                       # a third one without the folder
    src = UsbTrackSource(FakeMounts(a, b, c))
    assert [i.name for i in src.available()] == ["Modlin", "Poznań"]
    assert src.status() == ""


def test_at_most_max_files_are_read(stick):
    for i in range(5):
        _write_track(stick / "tracks", f"tor{i}.json", f"Tor {i}")
    src = UsbTrackSource(FakeMounts(stick), max_files=3)
    assert [i.name for i in src.available()] == ["Tor 0", "Tor 1", "Tor 2"]


def test_custom_folder_name_in_messages(stick):
    src = UsbTrackSource(FakeMounts(stick), folder="tory")
    assert src.available() == []
    assert src.status() == "Na pendrivie nie ma katalogu tory/"


def test_available_never_raises(stick):
    src = UsbTrackSource(BrokenMounts())
    assert src.available() == []
    assert src.status() != ""

    class ExplodingFormat:
        name, extensions = "boom", (".json",)

        def can_decode(self, data):
            return True

        def decode(self, data):
            raise RuntimeError("bug in a format")

        def encode(self, track):
            raise NotImplementedError

    _write_track(stick / "tracks", "poznan.json", "Poznań")
    src = UsbTrackSource(FakeMounts(stick), formats=(ExplodingFormat(),))
    assert src.available() == []
    assert src.status() != ""


def test_status_follows_the_last_scan(stick):
    src = UsbTrackSource(FakeMounts(stick))
    src.available()
    assert src.status() == "Na pendrivie nie ma katalogu tracks/"
    _write_track(stick / "tracks", "poznan.json", "Poznań")         # the folder appears later
    assert len(src.available()) == 1
    assert src.status() == ""


# ── load ────────────────────────────────────────────────────────────────────

def test_load_gives_an_imported_track(stick):
    _write_track(stick / "tracks", "poznan.json", "Poznań", id="poznan", sectors=(S1,),
                 source="recorded", created_at=1_791_370_000.0)
    src = UsbTrackSource(FakeMounts(stick))
    (info,) = src.available()
    track = src.load(info.id)
    assert track.source == "imported"
    assert (track.id, track.name, track.sectors, track.created_at) == \
        ("poznan", "Poznań", (S1,), 1_791_370_000.0)


def test_load_of_a_missing_file(stick):
    path = _write_track(stick / "tracks", "poznan.json", "Poznań")
    src = UsbTrackSource(FakeMounts(stick))
    src.available()
    os.remove(path)                                                 # pendrive pulled / file deleted
    with pytest.raises(TrackError, match="nie ma"):
        src.load(path)
    with pytest.raises(TrackError):
        src.load(str(stick / "tracks" / "nigdy.json"))


def test_load_of_a_damaged_file_gives_the_reason(stick):
    folder = stick / "tracks"
    folder.mkdir()
    (folder / "zly.json").write_bytes(b"\xff\xfe{")
    with pytest.raises(TrackError, match="UTF-8"):
        UsbTrackSource(FakeMounts(stick)).load(str(folder / "zly.json"))
    (folder / "notatki.txt").write_text("x")
    with pytest.raises(TrackError):
        UsbTrackSource(FakeMounts(stick)).load(str(folder / "notatki.txt"))


# ── wording ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("n, text", [
    (1, "Pominięto 1 plik, którego nie da się odczytać"),
    (2, "Pominięto 2 pliki, których nie da się odczytać"),
    (4, "Pominięto 4 pliki, których nie da się odczytać"),
    (5, "Pominięto 5 plików, których nie da się odczytać"),
    (11, "Pominięto 11 plików, których nie da się odczytać"),
    (12, "Pominięto 12 plików, których nie da się odczytać"),
    (14, "Pominięto 14 plików, których nie da się odczytać"),
    (21, "Pominięto 21 plików, których nie da się odczytać"),
    (22, "Pominięto 22 pliki, których nie da się odczytać"),
    (112, "Pominięto 112 plików, których nie da się odczytać"),
    (124, "Pominięto 124 pliki, których nie da się odczytać"),
])
def test_polish_plural_of_skipped_files(n, text):
    assert skipped_status(n) == text


# ── mounted media ───────────────────────────────────────────────────────────

def test_removable_media_lists_only_mount_points(tmp_path):
    base = tmp_path / "media" / "kierowca"
    for name in ("PENDRIVE", "KARTA", "pusty_katalog"):
        (base / name).mkdir(parents=True)
    (base / "plik.txt").write_text("x")
    mounted = {str(base / "PENDRIVE"), str(base / "KARTA")}
    media = RemovableMedia(bases=[str(base), str(tmp_path / "nie-ma")], ismount=lambda p: p in mounted)
    assert media.roots() == [str(base / "KARTA"), str(base / "PENDRIVE")]


def test_removable_media_never_raises(tmp_path):
    def broken_ismount(path):
        raise OSError("stale mount")

    (tmp_path / "USB").mkdir()
    assert RemovableMedia(bases=[str(tmp_path)], ismount=broken_ismount).roots() == []


def test_default_media_places():
    assert default_media_bases("kierowca") == ["/media/kierowca", "/run/media/kierowca"]
    assert RemovableMedia().bases == default_media_bases()


def test_the_source_describes_where_its_tracks_come_from():
    """The track list's side panel shows this — not text the screen assumes
    about every source."""
    source = UsbTrackSource(RemovableMedia([]))
    assert source.describe() == [("katalog", "tracks/"), ("pliki", "*.json (electra-track v1)")]
