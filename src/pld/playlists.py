"""Playlists stored as M3U8 text files in <music folder>/Playlists/.

An M3U8 file is a list of paths, one per line, each optionally preceded by a
"#EXTINF:-1,Artist - Title" line. Songs inside the music folder are written with
paths relative to the playlist folder, so the whole library can be moved or synced
(to a phone, for example) without breaking the playlists, and other players can
open the files too.

Every change rewrites the file atomically. Comments or durations written by other
programs are not preserved.
"""

import os
import re
import tempfile
from pathlib import Path
from typing import NamedTuple

from . import config
from .db import connect
from .library import Track
from .settings import load_settings
from .text import normalize

S = load_settings()[0]

_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class PlaylistRef(NamedTuple):
    """A playlist node in the tree."""

    name: str


class PlaylistEntry(NamedTuple):
    """A song node inside a playlist."""

    name: str  # playlist name
    index: int  # position in the playlist file
    track: Track


def safe_name(name: str) -> str:
    """A name that is valid as a file name: 'Road/Trip' -> 'Road_Trip'."""
    return _BAD_CHARS.sub("_", name).strip(" .")[:100] or "Untitled"


def playlist_dir() -> Path | None:
    """The playlists folder, or None while the music folder is not set."""
    cfg = config.load()
    if "music_dir" not in cfg:
        return None
    folder = Path(S.playlists.folder).expanduser()
    return folder if folder.is_absolute() else Path(cfg["music_dir"]) / folder


def _file(directory: Path, name: str) -> Path:
    return directory / f"{name}.m3u8"


def list_playlists(directory: Path | None) -> list[str]:
    if directory is None or not directory.is_dir():
        return []
    return sorted((p.stem for p in directory.glob("*.m3u8") if p.is_file()), key=str.casefold)


def count_entries(directory: Path, name: str) -> int:
    """How many songs a playlist has, without resolving them."""
    try:
        text = _file(directory, name).read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return 0
    lines = (line.strip() for line in text.splitlines())
    return sum(1 for line in lines if line and not line.startswith("#") and "://" not in line)


def _lookup(paths: list[str]) -> dict[str, Track]:
    """Songs known to the library index, by path (the index is a cache: unknown paths are fine)."""
    found: dict[str, Track] = {}
    connection = connect()
    try:
        for start in range(0, len(paths), 500):  # SQLite limits the number of parameters
            chunk = paths[start : start + 500]
            marks = ",".join("?" * len(chunk))
            rows = connection.execute(
                f"SELECT path, artist, album, track, title FROM tracks WHERE path IN ({marks})", chunk
            )
            for row in rows:
                found[row[0]] = Track(*row)
    finally:
        connection.close()
    return found


def read_playlist(directory: Path, name: str) -> list[Track]:
    """The songs of a playlist, in order. Songs missing from the index are built from the file."""
    path = _file(directory, name)
    text = path.read_text(encoding="utf-8-sig", errors="replace")

    entries: list[tuple[Path, str, str]] = []  # (absolute path, artist, title) as written in the file
    pending = ("", "")
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("#EXTINF:"):
            _, _, info = line.partition(",")
            artist, separator, title = info.partition(" - ")
            pending = (artist.strip(), title.strip()) if separator else ("", info.strip())
            continue
        if line.startswith("#") or "://" in line:  # comments; web streams are not supported
            continue
        song = Path(line)
        if not song.is_absolute():
            song = path.parent / song
        entries.append((Path(os.path.normpath(song)), *pending))
        pending = ("", "")

    known = _lookup([str(song) for song, _, _ in entries])
    tracks = []
    for song, artist, title in entries:
        track = known.get(str(song))
        if track is None:
            track = Track(str(song), artist or "Unknown", "", 0, title or song.stem)
        tracks.append(track)
    return tracks


def _entry_path(song: Path, directory: Path, music_dir: Path | None) -> str:
    """Relative to the playlist folder for songs in the music folder, absolute otherwise."""
    if music_dir is not None and music_dir in song.parents:
        return Path(os.path.relpath(song, directory)).as_posix()
    return song.as_posix()


def write_playlist(directory: Path, name: str, tracks: list[Track], music_dir: Path | None) -> None:
    lines = ["#EXTM3U"]
    for track in tracks:
        info = f"{track.artist} - {track.title}".replace("\n", " ").replace("\r", " ")
        lines.append(f"#EXTINF:-1,{info}")
        lines.append(_entry_path(Path(track.path), directory, music_dir))

    directory.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=directory, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            file.write("\n".join(lines) + "\n")
        os.chmod(temporary, 0o644)
        os.replace(temporary, _file(directory, name))  # atomic: a crash never leaves half a file
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def add_tracks(
    directory: Path,
    name: str,
    tracks: list[Track],
    music_dir: Path | None,
    allow_duplicates: bool,
) -> tuple[int, int, str]:
    """Add songs to a playlist, creating it if needed. Returns (added, skipped, final name)."""
    name = safe_name(name)
    existing = read_playlist(directory, name) if _file(directory, name).exists() else []
    present = {Path(t.path) for t in existing}

    new: list[Track] = []
    skipped = 0
    for track in tracks:
        song = Path(track.path)
        if not allow_duplicates and song in present:
            skipped += 1
            continue
        new.append(track)
        present.add(song)

    if new or not _file(directory, name).exists():
        write_playlist(directory, name, existing + new, music_dir)
    return len(new), skipped, name


def _checked(directory: Path, name: str, index: int, expected: str) -> list[Track]:
    """Read the playlist and make sure the song at `index` is still the one the user sees."""
    tracks = read_playlist(directory, name)
    if not (0 <= index < len(tracks)) or Path(tracks[index].path) != Path(expected):
        raise ValueError(f"'{name}' changed on disk: reloaded")
    return tracks


def remove_entry(directory: Path, name: str, index: int, expected: str, music_dir: Path | None) -> int:
    """Remove one song. Returns how many are left."""
    tracks = _checked(directory, name, index, expected)
    del tracks[index]
    write_playlist(directory, name, tracks, music_dir)
    return len(tracks)


def move_entry(
    directory: Path, name: str, index: int, expected: str, delta: int, music_dir: Path | None
) -> int:
    """Move one song up (delta < 0) or down (delta > 0). Returns its new position."""
    tracks = _checked(directory, name, index, expected)
    new_index = max(0, min(len(tracks) - 1, index + delta))
    if new_index != index:
        tracks.insert(new_index, tracks.pop(index))
        write_playlist(directory, name, tracks, music_dir)
    return new_index


def delete_playlist(directory: Path, name: str) -> None:
    _file(directory, name).unlink(missing_ok=True)


def choices(names: list[str], last: str | None, typed: str) -> list[tuple[str, bool]]:
    """What the picker lists: matching playlists (last used first), then 'create' for a new name.

    Each item is (name, is_new).
    """
    words = normalize(typed).split()
    matching = [n for n in names if all(w in normalize(n) for w in words)]
    wanted = typed.strip()
    # a typed name that maps onto an existing playlist ("Road/Trip" -> "Road_Trip") is that playlist
    exact = next((n for n in names if wanted and n.casefold() == safe_name(wanted).casefold()), None)
    if exact is not None and exact not in matching:
        matching.append(exact)

    matching.sort(key=lambda n: (n != last, n.casefold()))
    items = [(n, False) for n in matching]
    if wanted and exact is None:
        items.append((wanted, True))
    return items
