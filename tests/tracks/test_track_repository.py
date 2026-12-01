"""
Tests for backend/tracks/repository.py — the in-car track store (SQLite):
CRUD, unique names and ids, Polish ordering, and the one-time migration of
the old `track_profiles` table (backend/race/track_profile_service.py).
"""
import json
import math
import os
import sqlite3

import pytest

from backend.tracks.format import ElectraTrackJson
from backend.tracks.geo import LocalProjection, cross, distance_m
from backend.tracks.model import Gate, Track, TrackError
from backend.tracks.repository import SqliteTrackRepository

SF = Gate((52.41700, 16.81050), (52.41720, 16.81090))          # ~35 m
S1 = Gate((52.42010, 16.81500), (52.42030, 16.81540))

# DDL of the old table, copied from backend/race/track_profile_service.py
# (_SCHEMA) — that module goes away, the files it wrote stay in the cars.
OLD_SCHEMA = """
CREATE TABLE IF NOT EXISTS track_profiles (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    name            TEXT    NOT NULL UNIQUE,
    notes           TEXT    NOT NULL DEFAULT '',
    created_ts      REAL    NOT NULL,
    map_lat         REAL    NOT NULL DEFAULT 0.0,
    map_lon         REAL    NOT NULL DEFAULT 0.0,
    map_zoom        INTEGER NOT NULL DEFAULT 15,
    start_lat       REAL    NOT NULL DEFAULT 0.0,
    start_lon       REAL    NOT NULL DEFAULT 0.0,
    start_heading   REAL    NOT NULL DEFAULT 90.0,
    start_width     REAL    NOT NULL DEFAULT 50.0,
    sector1_lat     REAL    NOT NULL DEFAULT 0.0,
    sector1_lon     REAL    NOT NULL DEFAULT 0.0,
    sector1_heading REAL    NOT NULL DEFAULT 90.0,
    sector1_width   REAL    NOT NULL DEFAULT 50.0,
    sector2_lat     REAL    NOT NULL DEFAULT 0.0,
    sector2_lon     REAL    NOT NULL DEFAULT 0.0,
    sector2_heading REAL    NOT NULL DEFAULT 90.0,
    sector2_width   REAL    NOT NULL DEFAULT 50.0
);
"""


class Clock:
    def __init__(self, t=1_800_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


def _track(name, track_id=None, **kw):
    base = dict(id=track_id or name.lower().replace(" ", "-"), name=name, start_finish=SF)
    base.update(kw)
    return Track(**base)


def _loop(radius_m=150.0, n=40, origin=(52.4171, 16.8107)):
    proj = LocalProjection(origin)
    return tuple(proj.to_latlon((radius_m * math.cos(2 * math.pi * i / n),
                                 radius_m * math.sin(2 * math.pi * i / n))) for i in range(n + 1))


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / "tracks" / "track_profiles.db")        # directory doesn't exist yet


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def repo(db_path, clock):
    return SqliteTrackRepository(db_path, clock=clock)


# ── CRUD ────────────────────────────────────────────────────────────────────

def test_empty_repository(repo):
    assert repo.list() == []
    assert repo.get("nope") is None


def test_save_and_get_round_trip(repo):
    track = _track("Tor Poznań", "poznan", sectors=(S1,), centerline=_loop(), width_m=12.0,
                   source="recorded", created_at=1_791_370_000.0, notes="mokro")
    saved = repo.save(track)
    assert saved == repo.get("poznan")
    assert saved.name == "Tor Poznań" and saved.sectors == (S1,) and saved.notes == "mokro"
    assert saved.created_at == 1_791_370_000.0 and saved.source == "recorded"
    assert saved.length_m == pytest.approx(2 * math.pi * 150.0, rel=0.01)   # derived from the line
    assert len(saved.centerline) == len(track.centerline)
    assert max(distance_m(p, q) for p, q in zip(saved.centerline, track.centerline)) < 0.02


def test_stored_data_is_the_exchange_file(repo, db_path):
    repo.save(_track("Tor Poznań", "poznan"))
    with sqlite3.connect(db_path) as conn:
        (data, key) = conn.execute("SELECT data, name_key FROM tracks WHERE id = 'poznan'").fetchone()
    assert ElectraTrackJson().decode(data.encode("utf-8")).name == "Tor Poznań"
    assert key == "tor poznań"


def test_list_rows_and_polish_order(repo):
    for name in ("Modlin", "Łódź", "Lublin"):
        repo.save(_track(name, sectors=(S1,), created_at=1_700_000_000.0))
    infos = repo.list()
    assert [i.name for i in infos] == ["Lublin", "Łódź", "Modlin"]
    first = infos[0]
    assert (first.id, first.sector_count, first.length_m, first.source, first.created_at) == \
        ("lublin", 2, None, "recorded", 1_700_000_000.0)


def test_list_rows_match_the_stored_tracks(repo):
    repo.save(_track("Tor Poznań", "poznan", sectors=(S1,), centerline=_loop(), source="imported"))
    (info,) = repo.list()
    assert info == repo.get("poznan").info()
    assert info.length_m == pytest.approx(2 * math.pi * 150.0, rel=0.01)


def test_created_at_defaults_to_the_save_time(repo, clock):
    assert repo.save(_track("Tor")).created_at == clock.t


def test_same_name_gets_a_number(repo):
    assert repo.save(_track("Tor", "a")).name == "Tor"
    assert repo.save(_track("Tor", "b")).name == "Tor 2"
    assert repo.save(_track("tor", "c")).name == "tor 3"            # names compare case-insensitively
    assert sorted(i.name for i in repo.list()) == ["Tor", "Tor 2", "tor 3"]


def test_saving_the_same_id_replaces_the_track(repo, clock):
    repo.save(_track("Tor", "a"))
    clock.t += 60
    replaced = repo.save(_track("Tor", "a", sectors=(S1,)))
    assert replaced.name == "Tor"                                     # its own name isn't "taken"
    assert [i.sector_count for i in repo.list()] == [2]
    assert repo.get("a").sectors == (S1,)


def test_save_never_overwrites_another_track(repo):
    repo.save(_track("Tor", "a"))
    repo.save(_track("Inny", "b"))
    renamed_into = repo.save(_track("Tor", "b"))                       # b now wants a's name
    assert renamed_into.name == "Tor 2"
    assert repo.get("a").name == "Tor"


def test_save_refuses_an_invalid_track(repo):
    with pytest.raises(TrackError):
        repo.save(_track("   ", "a"))
    with pytest.raises(TrackError):
        repo.save(_track("Tor", "a", start_finish=Gate((52.0, 16.0), (52.0, 16.0))))
    assert repo.list() == []


def test_numbered_names_stay_within_the_length_limit(repo):
    long = "Kartodrom " + "x" * 30                                    # 40 characters
    repo.save(_track(long, "a"))
    second = repo.save(_track(long, "b"))
    assert len(second.name) == 40 and second.name.endswith(" 2")
    assert repo.unique_name(long) == second.name[:-2].rstrip() + " 3"


def test_unique_name_and_id(repo):
    assert repo.unique_name("Tor Poznań") == "Tor Poznań"
    assert repo.unique_id("Tor Poznań") == "tor-poznan"
    repo.save(_track("Tor Poznań", "tor-poznan"))
    assert repo.unique_name("  tor poznań ") == "tor poznań 2"
    assert repo.unique_name("Tor Poznań", exclude_id="tor-poznan") == "Tor Poznań"
    assert repo.unique_id("Tor Poznań") == "tor-poznan-2"
    repo.save(_track("Tor Poznań 2", "tor-poznan-2"))
    assert repo.unique_id("tor-poznan") == "tor-poznan-3"


def test_a_new_id_skips_the_reserved_ones(repo):
    """Ids sessions still point to, from tracks deleted since."""
    assert repo.unique_id("Owal testowy", reserved={"owal-testowy"}) == "owal-testowy-2"
    assert repo.unique_id("Owal testowy", reserved={"owal-testowy", "owal-testowy-2"}) == "owal-testowy-3"
    assert repo.unique_id("Koło", reserved={"owal-testowy"}) == "kolo"


def test_rename(repo, clock):
    repo.save(_track("Tor", "a"))
    repo.save(_track("Inny", "b"))
    renamed = repo.rename("a", "  Nowa nazwa ")
    assert renamed.name == "Nowa nazwa" and renamed.id == "a"
    assert repo.get("a").name == "Nowa nazwa"
    assert repo.rename("a", "NOWA NAZWA").name == "NOWA NAZWA"          # its own name, other case


@pytest.mark.parametrize("track_id, name, words", [
    ("a", "inny", "istnieje"),          # taken by "Inny" (case-insensitive)
    ("a", "   ", "pusta"),
    ("a", "x" * 41, "40"),
    ("zzz", "Cokolwiek", "Nie ma"),
])
def test_rename_refusals(repo, track_id, name, words):
    repo.save(_track("Tor", "a"))
    repo.save(_track("Inny", "b"))
    with pytest.raises(TrackError, match=words):
        repo.rename(track_id, name)
    assert repo.get("a").name == "Tor"


def test_delete(repo):
    repo.save(_track("Tor", "a"))
    assert repo.delete("a") is True
    assert repo.delete("a") is False
    assert repo.get("a") is None and repo.list() == []


def test_every_call_reads_the_file(repo, db_path):
    # No cache: a second repository on the same file (another part of the
    # app) sees every change at once.
    other = SqliteTrackRepository(db_path)
    repo.save(_track("Tor", "a"))
    assert [i.id for i in other.list()] == ["a"]
    other.delete("a")
    assert repo.get("a") is None


def test_a_damaged_row_is_skipped(repo, db_path):
    repo.save(_track("Tor", "a"))
    with sqlite3.connect(db_path) as conn:
        conn.execute("INSERT INTO tracks VALUES ('bad', 'Zły', 'zły', '{not json', 0, 0)")
    assert [i.id for i in repo.list()] == ["a"]
    assert repo.get("bad") is None


# ── migration of the old track_profiles table ──────────────────────────────

def _old_db(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with sqlite3.connect(path) as conn:
        conn.executescript(OLD_SCHEMA)
        for row in rows:
            cols = ", ".join(row)
            marks = ", ".join("?" for _ in row)
            conn.execute(f"INSERT INTO track_profiles ({cols}) VALUES ({marks})", tuple(row.values()))


def _old_rows(path):
    with sqlite3.connect(path) as conn:
        return conn.execute("SELECT * FROM track_profiles ORDER BY id").fetchall()


POZNAN = dict(name="Poznań", notes="stary tor", created_ts=1_700_000_000.0, map_lat=52.4, map_lon=16.8,
              start_lat=52.4170, start_lon=16.8105, start_heading=90.0, start_width=30.0,
              sector1_lat=52.4201, sector1_lon=16.8150, sector1_heading=0.0, sector1_width=20.0,
              sector2_lat=52.4185, sector2_lon=16.8032, sector2_heading=180.0, sector2_width=25.0)
MODLIN = dict(name="Modlin", created_ts=1_710_000_000.0,                 # only sector 2 was set
              start_lat=52.4500, start_lon=20.6500, start_heading=0.0, start_width=40.0,
              sector2_lat=52.4600, sector2_lon=20.6600, sector2_heading=270.0, sector2_width=15.0)
EMPTY = dict(name="Nieustawiony", created_ts=1_720_000_000.0)            # start line still 0/0


def test_migration_brings_the_old_tracks_over(db_path):
    _old_db(db_path, [POZNAN, MODLIN, EMPTY])
    repo = SqliteTrackRepository(db_path)
    infos = repo.list()
    assert [(i.name, i.sector_count, i.source) for i in infos] == \
        [("Modlin", 2, "migrated"), ("Poznań", 3, "migrated")]
    poznan = repo.get(next(i.id for i in infos if i.name == "Poznań"))
    assert poznan.created_at == 1_700_000_000.0 and poznan.notes == "stary tor"
    assert poznan.centerline == () and poznan.length_m is None
    # sectors kept in driving order: sector 1 then sector 2
    assert distance_m(poznan.sectors[0].midpoint(), (52.4201, 16.8150)) < 0.05
    assert distance_m(poznan.sectors[1].midpoint(), (52.4185, 16.8032)) < 0.05
    modlin = repo.get(next(i.id for i in infos if i.name == "Modlin"))
    assert len(modlin.sectors) == 1
    assert distance_m(modlin.sectors[0].midpoint(), (52.4600, 20.6600)) < 0.05


def test_migrated_start_gate_is_square_to_the_old_heading(db_path):
    _old_db(db_path, [POZNAN, MODLIN])
    repo = SqliteTrackRepository(db_path)
    by_name = {i.name: repo.get(i.id) for i in repo.list()}
    # heading 90° (driving east): the gate runs north–south, a (driver's left) north
    gate = by_name["Poznań"].start_finish
    assert gate.length_m() == pytest.approx(30.0, abs=0.05)
    assert distance_m(gate.midpoint(), (52.4170, 16.8105)) < 0.05
    assert gate.a[0] > gate.b[0] and gate.a[1] == pytest.approx(gate.b[1], abs=1e-7)
    proj = LocalProjection(gate.midpoint())
    a, b = proj.to_xy(gate.a), proj.to_xy(gate.b)
    assert cross((b[0] - a[0], b[1] - a[1]), (1.0, 0.0)) > 0          # driving east crosses forward
    # heading 0° (driving north): the gate runs west–east, a west
    gate = by_name["Modlin"].start_finish
    assert gate.length_m() == pytest.approx(40.0, abs=0.05)
    assert gate.a[1] < gate.b[1] and gate.a[0] == pytest.approx(gate.b[0], abs=1e-7)


def test_migration_runs_once_and_leaves_the_old_table_alone(db_path):
    _old_db(db_path, [POZNAN, MODLIN, EMPTY])
    before = _old_rows(db_path)
    repo = SqliteTrackRepository(db_path)
    assert len(repo.list()) == 2
    repo.delete(repo.list()[0].id)                                   # the driver deletes one
    again = SqliteTrackRepository(db_path)
    assert len(again.list()) == 1                                    # not migrated a second time
    assert _old_rows(db_path) == before
    with sqlite3.connect(db_path) as conn:
        (marker,) = conn.execute("SELECT value FROM meta WHERE key = 'legacy_migrated'").fetchone()
    assert json.loads(marker)["tracks"] == 2


def test_migration_keeps_names_unique_and_valid(db_path):
    long = "Bardzo długa nazwa starego toru wyścigowego w Polsce"      # > 40 characters
    _old_db(db_path, [dict(POZNAN, name="Tor"), dict(MODLIN, name="tor"), dict(POZNAN, name=long)])
    names = sorted(i.name for i in SqliteTrackRepository(db_path).list())
    assert names[:2] == ["Bardzo długa nazwa starego toru wyścigow", "Tor"]
    assert names[2] == "tor 2"


def test_migration_repairs_unusable_old_widths(db_path):
    _old_db(db_path, [dict(POZNAN, start_width=0.0), dict(MODLIN, start_width=900.0)])
    repo = SqliteTrackRepository(db_path)
    widths = {i.name: repo.get(i.id).start_finish.length_m() for i in repo.list()}
    assert widths["Poznań"] == pytest.approx(50.0, abs=0.05)         # the old default
    assert widths["Modlin"] == pytest.approx(199.5, abs=0.1)         # just inside the longest gate allowed


def test_a_bad_old_row_does_not_stop_the_others(db_path):
    _old_db(db_path, [dict(POZNAN, start_lat=95.0), MODLIN])
    assert [i.name for i in SqliteTrackRepository(db_path).list()] == ["Modlin"]


def test_no_old_table_is_fine(db_path):
    repo = SqliteTrackRepository(db_path)
    repo.save(_track("Tor", "a"))
    assert [i.name for i in SqliteTrackRepository(db_path).list()] == ["Tor"]


# ── review 2026-10-07 ────────────────────────────────────────────────────────

def test_stored_centre_line_is_capped_for_the_lap_timer(tmp_path):
    """Whatever line a track is saved with, the car keeps at most
    MAX_CENTERLINE_POINTS so the 25 Hz lap timer can search it."""
    import math
    from backend.tracks.geo import LocalProjection
    from backend.tracks.model import MAX_CENTERLINE_POINTS
    proj = LocalProjection((52.40, 16.80))
    line = tuple(proj.to_latlon((600 * math.cos(2 * math.pi * i / 20000) + 3 * math.sin(i / 7.0),
                                 400 * math.sin(2 * math.pi * i / 20000))) for i in range(20000))
    a, b = proj.to_latlon((600.0, -15.0)), proj.to_latlon((600.0, 15.0))
    from backend.tracks.model import Gate, Track
    repo = SqliteTrackRepository(str(tmp_path / "t.db"))
    stored = repo.save(Track("gesty", "Gęsty", Gate(a, b), centerline=line))
    assert 3 <= len(stored.centerline) <= MAX_CENTERLINE_POINTS
    assert len(repo.get("gesty").centerline) == len(stored.centerline)


@pytest.mark.parametrize("width", [500.0, 200.0, 3.0, 0.5])
@pytest.mark.parametrize("lat, lon", [(52.41, 16.81), (49.9, 19.4), (54.3, 18.6)])
@pytest.mark.parametrize("heading", [0.0, 45.0, 90.0, 180.0, 270.0])
def test_migration_keeps_tracks_whose_width_was_at_or_past_the_limits(tmp_path, width, lat, lon, heading):
    import sqlite3
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript(OLD_SCHEMA)
    con.execute("INSERT INTO track_profiles (name, created_ts, start_lat, start_lon, start_heading, start_width) "
                "VALUES (?,?,?,?,?,?)", ("Stary", 1.0, lat, lon, heading, width))
    con.commit()
    con.close()
    names = [t.name for t in SqliteTrackRepository(str(path)).list()]
    assert names == ["Stary"]
