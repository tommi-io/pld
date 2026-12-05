"""Genres: the genre tag in the files, and the preview → apply → undo workflow of 'pld genres'."""

from pathlib import Path

import mutagen
from mutagen.mp3 import EasyMP3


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
