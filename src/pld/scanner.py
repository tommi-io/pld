import re
from pathlib import Path

import mutagen

from .db import connect
from .text import normalize

AUDIO_EXTS = {".mp3", ".flac", ".opus", ".m4a", ".ogg", ".wav"}

# " feat. X", " (ft. X)", " featuring X" ... up to the end of the string
_FEAT = re.compile(r"\s*[(\[]?\s*\b(?:feat|ft|featuring)\b\.?.*$", re.IGNORECASE)


def main_artist(artist: str) -> str:
    """'Gorillaz feat. De La Soul' -> 'Gorillaz'."""
    return _FEAT.sub("", artist).strip() or artist


def read_tags(path: Path) -> tuple[str, str, str, str, int, str]:
    """Returns (artist, album artist, album, title, track number, genre)."""
    try:
        audio = mutagen.File(path, easy=True)
    except Exception:
        audio = None
    tags = audio.tags if audio is not None and audio.tags else {}

    def first(key: str, default: str) -> str:
        values = tags.get(key)
        return values[0] if values else default

    # if tags are missing, fall back on Artist/Album/Title.ext from the path
    artist = first("artist", path.parent.parent.name)
    album_artist = first("albumartist", "") or main_artist(artist)
    album = first("album", path.parent.name)
    title = first("title", path.stem)
    try:
        track = int(first("tracknumber", "0").split("/")[0])
    except ValueError:
        track = 0
    return artist, album_artist, album, title, track, first("genre", "")


def scan(music_dir: Path) -> tuple[int, int, int]:
    """Update the index. Returns (added, updated, removed)."""
    con = connect()
    known = dict(con.execute("SELECT path, mtime FROM tracks"))
    seen: set[str] = set()
    added = updated = 0

    for p in music_dir.rglob("*"):
        if p.suffix.lower() not in AUDIO_EXTS or not p.is_file():
            continue
        path = str(p)
        seen.add(path)
        mtime = p.stat().st_mtime
        if known.get(path) == mtime:
            continue  # unchanged: do not read the tags again
        artist, album_artist, album, title, track, genre = read_tags(p)
        hay = normalize(f"{artist} {album_artist} {album} {title}")
        con.execute(
            "INSERT OR REPLACE INTO tracks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (path, mtime, artist, album_artist, album, title, track, hay, genre),
        )
        if path in known:
            updated += 1
        else:
            added += 1

    gone = [(path,) for path in known if path not in seen]
    con.executemany("DELETE FROM tracks WHERE path = ?", gone)
    con.commit()
    con.close()
    return added, updated, len(gone)
