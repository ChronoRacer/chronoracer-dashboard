"""
Track sources: where tracks to import come from.

The import screen takes any TrackSource — today the pendrive (UsbTrackSource),
later the pit wall or the server as another implementation — and never knows
how a source finds its tracks. A source only reads: storing an imported track
is the repository's job (backend/tracks/repository.py).

A pendrive is foreign, unreliable input: pulled out mid-scan, files from other
apps, damaged copies. Listing therefore never raises; what went wrong is one
Polish sentence in status() for the driver
(docs/superpowers/specs/2026-10-07-menu-glowne-design.md §1.5).
"""
import getpass
import os
from dataclasses import replace
from typing import Callable, Optional, Protocol, Sequence

from backend.tracks.format import FORMATS, MAX_FILE_BYTES, TrackFormat
from backend.tracks.model import Track, TrackError, TrackInfo, name_sort_key

NO_MEDIA = "Brak pendrive’a"
SCAN_FAILED = "Nie udało się odczytać pendrive’a"
IMPORTED = "imported"
# A track file is never bigger than the format allows; one byte more lets the
# format say "too big" instead of the source reading a huge file into memory.
_READ_LIMIT = MAX_FILE_BYTES + 1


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


class MediaMounts(Protocol):
    def roots(self) -> list[str]:
        """Top directories of the removable media mounted now."""


def default_media_bases(user: Optional[str] = None) -> list[str]:
    """Where desktop automounters (udisks2) mount removable media."""
    user = user or _current_user()
    return [f"/media/{user}", f"/run/media/{user}"]


def _current_user() -> str:
    try:
        return getpass.getuser()
    except Exception:                  # no USER and no passwd entry (odd containers)
        return str(os.getuid())


class RemovableMedia:
    """MediaMounts from the automount directories: every mount point directly
    under them (an empty directory left behind after unplugging is not one)."""

    def __init__(self, bases: Optional[Sequence[str]] = None,
                 ismount: Callable[[str], bool] = os.path.ismount):
        self.bases = list(bases) if bases is not None else default_media_bases()
        self._ismount = ismount

    def roots(self) -> list[str]:
        out: list[str] = []
        for base in self.bases:
            for entry in _entries(base):
                try:
                    if entry.is_dir() and self._ismount(entry.path) and entry.path not in out:
                        out.append(entry.path)
                except OSError:        # a stale mount can fail even stat()
                    continue
        return out


def skipped_status(n: int) -> str:
    """"Pominięto N plików, których nie da się odczytać" with the Polish
    plural: 1 plik / 2–4 pliki (but 12–14 plików) / 5+ plików."""
    if n == 1:
        return "Pominięto 1 plik, którego nie da się odczytać"
    word = "pliki" if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14) else "plików"
    return f"Pominięto {n} {word}, których nie da się odczytać"


class UsbTrackSource:
    """Track files in a `tracks/` folder (any letter case — FAT sticks often
    show TRACKS) at the top of every mounted pendrive. A track's id is the
    path of its file. Hidden files (macOS leaves `._name.json` copies on FAT)
    and subfolders are ignored; files with a track extension that no format
    can read are counted for the status."""

    label = "Pendrive"

    def __init__(self, mounts: MediaMounts, formats: Sequence[TrackFormat] = FORMATS,
                 folder: str = "tracks", max_files: int = 200):
        self._mounts = mounts
        self._formats = tuple(formats)
        self._folder = folder
        self._max_files = max_files
        self._status = ""

    def available(self) -> list[TrackInfo]:
        try:
            infos, self._status = self._scan()
        except Exception as e:            # the import screen polls this; it must not crash it
            print(f"[tracks] pendrive scan failed: {e!r}")
            infos, self._status = [], SCAN_FAILED
        return infos

    def status(self) -> str:
        return self._status

    def load(self, track_id: str) -> Track:
        try:
            track = self._decode_file(track_id)
        except FileNotFoundError:
            raise TrackError("Pliku toru nie ma już na pendrivie") from None
        except OSError as e:
            print(f"[tracks] can't read {track_id}: {e}")
            raise TrackError("Nie da się odczytać pliku toru z pendrive’a") from None
        return replace(track, source=IMPORTED)

    # ── internals ────────────────────────────────────────────────────────

    def _scan(self) -> tuple[list[TrackInfo], str]:
        roots = self._mounts.roots()
        if not roots:
            return [], NO_MEDIA
        folders = [f for root in roots for f in self._track_folders(root)]
        if not folders:
            return [], f"Na pendrivie nie ma katalogu {self._folder}/"
        infos: list[TrackInfo] = []
        skipped = 0
        for path in self._track_files(folders):
            try:
                track = self._decode_file(path)
            except Exception as e:        # one bad file must not hide the good ones
                skipped += 1
                print(f"[tracks] skipped {path}: {e}")
                continue
            infos.append(replace(track.info(), id=path, source=IMPORTED))
        infos.sort(key=lambda info: (name_sort_key(info.name), info.id))
        if skipped:
            return infos, skipped_status(skipped)
        if not infos:
            return [], f"Brak plików torów w {self._folder}/"
        return infos, ""

    def _track_folders(self, root: str) -> list[str]:
        wanted = self._folder.casefold()
        return [e.path for e in _entries(root)
                if e.name.casefold() == wanted and _is_dir(e)]

    def _track_files(self, folders: list[str]) -> list[str]:
        files = [e.path for folder in folders for e in _entries(folder)
                 if not e.name.startswith(".") and self._formats_for(e.name) and _is_file(e)]
        if len(files) > self._max_files:
            print(f"[tracks] {len(files)} track files on the pendrive; reading the first {self._max_files}")
        return files[:self._max_files]

    def _formats_for(self, filename: str) -> list[TrackFormat]:
        ext = os.path.splitext(filename)[1].lower()
        return [f for f in self._formats if ext in f.extensions]

    def _decode_file(self, path: str) -> Track:
        """The track in the file at `path`: the first format (by extension)
        that recognises the content, or — when none does — the first one by
        extension, so its decode() says what is wrong with the file."""
        candidates = self._formats_for(os.path.basename(path))
        if not candidates:
            raise TrackError("To nie jest plik toru")
        with open(path, "rb") as f:
            data = f.read(_READ_LIMIT)
        fmt = next((c for c in candidates if c.can_decode(data)), candidates[0])
        return fmt.decode(data)


def _entries(directory: str) -> list[os.DirEntry]:
    """Directory entries sorted by name; [] when it can't be listed (gone,
    unplugged, no permission)."""
    try:
        with os.scandir(directory) as it:
            return sorted(it, key=lambda e: e.name)
    except OSError:
        return []


def _is_dir(entry: os.DirEntry) -> bool:
    try:
        return entry.is_dir()
    except OSError:
        return False


def _is_file(entry: os.DirEntry) -> bool:
    try:
        return entry.is_file()
    except OSError:
        return False
