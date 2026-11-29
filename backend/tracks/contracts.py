"""
The tracks package's contracts — what the screens, the race mode and the
lap timer depend on, kept apart from the implementations (SQLite, the
pendrive's files, the GPS-fed recorder) so nothing above has to import them.

  TrackRepository  where the car keeps its tracks (SqliteTrackRepository)
  TrackSource      where tracks to import come from (UsbTrackSource; the pit
                   wall / server later)
  MediaMounts      which removable media are mounted (RemovableMedia)
  TraceRecorder    records the line a car drives (TrackRecorder)
"""
from __future__ import annotations      # `list` is a method name below: annotations stay unevaluated
from typing import Optional, Protocol

from backend.tracks.model import RecordedTrace, Track, TrackInfo
from backend.tracks.geo import LatLon


class TrackRepository(Protocol):
    def list(self) -> list[TrackInfo]:
        """Every track, in Polish alphabetical order of the name."""

    def get(self, track_id: str) -> Optional[Track]: ...

    def save(self, track: Track) -> Track:
        """Insert, or replace the track with the same id. A name already used
        by another track gets " 2", " 3"… — a save never overwrites a
        different track. Returns the track as stored."""

    def rename(self, track_id: str, name: str) -> Track:
        """TrackError (Polish) when there is no such track, the name is bad
        or another track has it."""

    def delete(self, track_id: str) -> bool: ...

    def unique_name(self, base: str, exclude_id: Optional[str] = None) -> str:
        """`base`, or "base 2", "base 3"… — the first one no other track has."""

    def unique_id(self, base: str) -> str:
        """slugify(base), or "slug-2", "slug-3"… — the first id not in use."""


class TrackSource(Protocol):
    label: str                                     # what the menu calls it ("Pendrive")

    def available(self) -> list[TrackInfo]:
        """Tracks this source has now (id = the source's own reference to
        one). Never raises: problems give [] and a status()."""

    def load(self, track_id: str) -> Track:
        """The whole track, source "imported"; TrackError (TrackFormatError
        for a bad file) with the reason in Polish."""

    def status(self) -> str:
        """"" when the last available() went fine, else why (Polish)."""

    def describe(self) -> list[tuple[str, str]]:
        """Where its tracks come from, as (label, value) lines for the menu —
        e.g. ("katalog", "tracks/"), ("pliki", "*.json (electra-track v1)")."""


class MediaMounts(Protocol):
    def roots(self) -> list[str]:
        """Top directories of the removable media mounted now."""


class TraceRecorder(Protocol):
    """Records the driven line between start() and stop() (fed GPS samples
    elsewhere); the recording screen reads its progress."""

    def start(self) -> None: ...
    def stop(self) -> RecordedTrace: ...

    @property
    def recording(self) -> bool: ...
    @property
    def point_count(self) -> int: ...
    @property
    def distance_m(self) -> float: ...
    @property
    def elapsed_s(self) -> float: ...

    def snapshot(self, max_points: int = 400) -> list[LatLon]: ...
