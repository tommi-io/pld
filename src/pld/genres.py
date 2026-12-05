"""Genres: the genre tag in the files, and the preview → apply → undo workflow of 'pld genres'."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import mutagen
from mutagen.mp3 import EasyMP3

from .db import connect
from .musicbrainz import album_genre
from .paths import cache_dir
from .scanner import scan


def read_genre(path: Path) -> str:
    """The file's first genre, "" if it has none or cannot be read."""
    try:
        audio = mutagen.File(path, easy=True)
    except Exception:
        return ""
    if audio is None or not audio.tags:
        return ""
    values = audio.tags.get("genre")
    return values[0] if values else ""


def write_genre(path: Path, genre: str) -> None:
    """Set the genre; "" removes it. Only the genre tag changes."""
    audio = mutagen.File(path, easy=True)
    if audio is None:
        raise ValueError(f"not an audio file: {path}")
    if audio.tags is None:
        if not genre:
            return
        audio.add_tags()
    if genre:
        audio["genre"] = [genre]
    elif "genre" in audio:
        del audio["genre"]
    if isinstance(audio, EasyMP3):
        audio.save(v2_version=3)
    else:
        audio.save()


# --- pld genres: preview -> apply -> undo ---
class Row(NamedTuple):
    genre: str  # "" = leave this album alone
    album_artist: str
    album: str
    source: str  # "album", "artist" or "not found": where the genre came from


Lookup = Callable[[str, str], tuple[str, str]]

_HEADER = """\
# pld genres: one line per album that has songs without a genre.
# Columns, separated by a TAB: genre, album artist, album, where the genre came from
# (album = the album's own genre on MusicBrainz, artist = the artist's main genre).
# Fix any genre you like; an empty genre (or a deleted line) leaves that album alone.
# Then run: pld genres apply
"""


def preview_path() -> Path:
    return cache_dir() / "genres-preview.tsv"


def undo_path() -> Path:
    return cache_dir() / "genres-undo.json"


def _clean(text: str) -> str:
    """A field that fits in one TSV cell: no tabs, no line breaks."""
    return " ".join(text.split())


def _albums(only_missing: bool) -> dict[tuple[str, str], list[str]]:
    """(album artist, album) -> paths, from the index; names cleaned like the preview's."""
    con = connect()
    rows = con.execute("SELECT path, album_artist, album, genre FROM tracks ORDER BY path").fetchall()
    con.close()
    albums: dict[tuple[str, str], list[str]] = {}
    for path, album_artist, album, genre in rows:
        if only_missing and genre:
            continue
        albums.setdefault((_clean(album_artist), _clean(album)), []).append(path)
    return albums


def build_preview(
    music_dir: Path,
    lookup: Lookup = album_genre,
    progress: Callable[[int, int, Row], None] | None = None,
) -> list[Row]:
    """Look up a genre for every album with at least one song without a genre."""
    scan(music_dir)
    keys = sorted(_albums(only_missing=True), key=lambda k: (k[0].casefold(), k[1].casefold()))
    rows = []
    for i, (album_artist, album) in enumerate(keys, 1):
        genre, source = lookup(album_artist, album)
        row = Row(_clean(genre), album_artist, album, source)
        rows.append(row)
        if progress:
            progress(i, len(keys), row)
    return rows


def write_preview(rows: list[Row], path: Path | None = None) -> Path:
    path = path or preview_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = ["\t".join(_clean(field) for field in row) for row in rows]
    path.write_text(_HEADER + "\n".join(lines) + "\n", encoding="utf-8")
    return path


def read_preview(path: Path | None = None) -> list[Row]:
    rows = []
    for line in (path or preview_path()).read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        fields = [field.strip() for field in line.split("\t")]
        fields += [""] * (4 - len(fields))
        rows.append(Row(*fields[:4]))
    return rows


def _load_log() -> dict[str, str]:
    try:
        return json.loads(undo_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_log(log: dict[str, str]) -> None:
    undo_path().parent.mkdir(parents=True, exist_ok=True)
    undo_path().write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")


def apply(rows: list[Row], music_dir: Path) -> tuple[int, int]:
    """Write each row's genre into the album's files that have none. Returns (written, skipped)."""
    albums = _albums(only_missing=False)
    log = _load_log()
    written = skipped = 0
    for row in rows:
        if not row.genre:
            continue
        todo = []
        for path in albums.get((row.album_artist, row.album), []):
            p = Path(path)
            if not p.is_file():
                skipped += 1
            elif not read_genre(p):  # never overwrite a genre that is already there
                todo.append(p)
                log.setdefault(path, "")  # the first value is the original one
        if not todo:
            continue
        _save_log(log)  # before writing: an interrupted run can still be undone
        for p in todo:
            try:
                write_genre(p, row.genre)
                written += 1
            except Exception:
                skipped += 1
    scan(music_dir)
    return written, skipped


def undo(music_dir: Path) -> tuple[int, int]:
    """Put back the genres the files had before 'apply'. Returns (restored, skipped)."""
    if not undo_path().exists():
        return 0, 0
    restored = skipped = 0
    for path, previous in _load_log().items():
        try:
            write_genre(Path(path), previous)
            restored += 1
        except Exception:
            skipped += 1
    undo_path().unlink()
    scan(music_dir)
    return restored, skipped
