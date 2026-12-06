"""Genres: the genre tag in the files, and the preview → apply → undo workflow of 'pld genres'."""

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

import mutagen
from mutagen.id3 import ID3, ID3NoHeaderError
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


def read_genre_strict(path: Path) -> str:
    """Like read_genre, but an unreadable or missing file raises instead of reading as ""."""
    audio = mutagen.File(path, easy=True)
    if audio is None:
        raise ValueError(f"not an audio file: {path}")
    values = (audio.tags or {}).get("genre")
    return values[0] if values else ""


def _id3_major(path: Path) -> int:
    """4 for a file already tagged ID3v2.4, else 3 (what pld's downloads use)."""
    try:
        return 4 if ID3(path).version >= (2, 4, 0) else 3
    except ID3NoHeaderError:
        return 3


def write_genre(path: Path, genre: str) -> None:
    """Set the genre; "" removes it. Only the genre tag changes."""
    audio = mutagen.File(path, easy=True)
    if audio is None:
        raise ValueError(f"not an audio file: {path}")
    if not genre and (audio.tags is None or "genre" not in audio.tags):
        return  # nothing to remove: leave the file exactly as it is
    if audio.tags is None:
        audio.add_tags()
    if genre:
        audio["genre"] = [genre]
    else:
        del audio["genre"]
    if isinstance(audio, EasyMP3):
        # keep the file's own ID3 version: saving a v2.4 file as v2.3 would drop
        # v2.4-only tags (sort order, original date...) and merge multi-value fields
        audio.save(v2_version=_id3_major(path))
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
# (album = the album's own genre on MusicBrainz, artist = the artist's main genre,
# error = MusicBrainz did not answer: run 'pld genres' again to retry only those).
# Fix any genre you like; an empty genre (or a deleted line) leaves that album alone.
# Running 'pld genres' again keeps your edits; delete this file to start over.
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
    previous: list[Row] | None = None,
) -> list[Row]:
    """Look up a genre for every album with at least one song without a genre.

    Albums already in `previous` (an earlier preview, maybe edited) keep their row as it is,
    except those whose lookup failed ("error"): only those are asked again.
    """
    known = {(r.album_artist, r.album): r for r in previous or [] if r.source != "error"}
    scan(music_dir)
    keys = sorted(_albums(only_missing=True), key=lambda k: (k[0].casefold(), k[1].casefold()))
    rows = []
    for i, (album_artist, album) in enumerate(keys, 1):
        if (album_artist, album) in known:
            row = known[(album_artist, album)]
        else:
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
    """The preview's rows. ValueError for a line without its tabs (e.g. turned into spaces)."""
    rows = []
    lines = (path or preview_path()).read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, 1):
        if not line.strip() or line.startswith("#"):
            continue
        fields = [field.strip() for field in line.split("\t")]
        if len(fields) < 3:
            raise ValueError(
                f"line {number} of {path or preview_path()} does not have its columns separated by TABs"
                " (did the editor turn them into spaces?)"
            )
        fields += [""] * (4 - len(fields))
        rows.append(Row(*fields[:4]))
    return rows


def unmatched(rows: list[Row]) -> list[Row]:
    """Rows with a genre whose album is not in the library (e.g. a name edited in the preview)."""
    albums = _albums(only_missing=False)
    return [row for row in rows if row.genre and (row.album_artist, row.album) not in albums]


# The undo log: {path: genre written by 'apply'}. Only files that had no genre are written,
# so undoing means removing the genre, if it is still the one 'apply' wrote.
def _load_log() -> dict[str, str]:
    try:
        text = undo_path().read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    try:
        log = json.loads(text)
        if not isinstance(log, dict) or not all(isinstance(v, str) for v in log.values()):
            raise ValueError
        return log
    except ValueError:
        raise ValueError(f"the undo log is damaged: {undo_path()} (it was left as it is)") from None


def _save_log(log: dict[str, str]) -> None:
    """Atomic: a crash leaves either the old log or the new one, never half of it."""
    undo_path().parent.mkdir(parents=True, exist_ok=True)
    tmp = undo_path().with_suffix(".tmp")
    tmp.write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, undo_path())


def apply(rows: list[Row], music_dir: Path) -> tuple[int, int]:
    """Write each row's genre into the album's files that have none. Returns (written, skipped)."""
    log = _load_log()  # first: a damaged log stops everything before any file is touched
    albums = _albums(only_missing=False)
    written = skipped = 0
    for row in rows:
        if not row.genre:
            continue
        todo = []
        for path in albums.get((row.album_artist, row.album), []):
            if not Path(path).is_file():
                skipped += 1
            elif not read_genre(Path(path)):  # never overwrite a genre that is already there
                todo.append(path)
        if not todo:
            continue
        log.update({path: row.genre for path in todo})
        _save_log(log)  # before writing: an interrupted run can still be undone
        failed = []
        for path in todo:
            try:
                write_genre(Path(path), row.genre)
                written += 1
            except Exception:
                failed.append(path)
        if failed:  # not written: nothing to undo there
            skipped += len(failed)
            for path in failed:
                del log[path]
            _save_log(log)
    scan(music_dir)
    return written, skipped


def undo(music_dir: Path) -> tuple[int, int]:
    """Remove the genres 'apply' wrote. Returns (restored, skipped).

    A genre changed since 'apply' is left alone. A file that cannot be reached now (missing,
    locked) stays in the log, so a later undo can still restore it.
    """
    if not undo_path().exists():
        return 0, 0
    restored = skipped = 0
    left: dict[str, str] = {}
    for path, written in _load_log().items():
        try:
            if read_genre_strict(Path(path)) == written:
                write_genre(Path(path), "")
                restored += 1
            else:
                skipped += 1  # changed by hand since 'apply': not ours to touch
        except Exception:
            skipped += 1
            left[path] = written
    if left:
        _save_log(left)
    else:
        undo_path().unlink()
    scan(music_dir)
    return restored, skipped
