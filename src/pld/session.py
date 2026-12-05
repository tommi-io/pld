"""The queue as it was when pld closed: session.json, next to config.json.

Written by pld on every queue or song change and on exit; read once at start.
A missing, broken or hand-edited file is simply ignored.
"""

import json
import math
import os
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .library import Track
from .paths import config_dir

REPEAT_MODES = ("off", "all", "one")
MAX_VOLUME = 130  # mpv's default volume-max


@dataclass
class Session:
    tracks: list[Track]
    index: int | None  # the current song, None if none
    position: float  # seconds into the current song
    repeat: str  # one of REPEAT_MODES
    volume: float


def session_path() -> Path:
    return config_dir() / "session.json"


def save(s: Session) -> None:
    path = session_path()
    data = {
        "tracks": [list(t) for t in s.tracks],
        "index": s.index,
        "position": s.position,
        "repeat": s.repeat,
        "volume": s.volume,
    }
    tmp = path.with_name(path.name + ".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)  # a crash mid-write never leaves half a file
    except OSError:
        pass  # not being able to save the queue must not break the player


def _number(value, low: float, high: float) -> bool:
    """A real number (not NaN, not infinite, not a bool) between low and high."""
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and low <= value <= high
    )


def _track(row) -> Track | None:
    if not (isinstance(row, list) and len(row) == 5):
        return None
    path, artist, album, number, title = row
    if not all(isinstance(v, str) for v in (path, artist, album, title)):
        return None
    if not isinstance(number, int) or isinstance(number, bool):
        return None
    return Track(path, artist, album, number, title)


def load() -> Session | None:
    try:
        data = json.loads(session_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("tracks"), list):
        return None
    tracks = [_track(row) for row in data["tracks"]]
    if any(t is None for t in tracks):
        return None
    index = data.get("index")
    if index is not None and not (
        isinstance(index, int) and not isinstance(index, bool) and 0 <= index < len(tracks)
    ):
        return None
    position, volume, repeat = data.get("position"), data.get("volume"), data.get("repeat")
    if not (
        _number(position, 0, math.inf)
        and _number(volume, 0, MAX_VOLUME)
        and repeat in REPEAT_MODES
    ):
        return None
    return Session(tracks, index, float(position), repeat, float(volume))


def prune(s: Session, exists: Callable[[str], bool] = os.path.exists) -> Session:
    """Drop the songs whose file is gone. If the current one is gone, the next one that
    is still there becomes current (from the start), or none if none follows."""
    kept: list[Track] = []
    index: int | None = None
    position = s.position
    for i, t in enumerate(s.tracks):
        alive = exists(t.path)
        if s.index is not None and i == s.index:
            index = len(kept)  # this song if it is there, otherwise the next one kept
            if not alive:
                position = 0.0
        if alive:
            kept.append(t)
    if index is not None and index >= len(kept):
        index = None
    return Session(kept, index, position if index is not None else 0.0, s.repeat, s.volume)
