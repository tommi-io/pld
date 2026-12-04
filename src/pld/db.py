import sqlite3
from pathlib import Path

from .paths import cache_dir

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks (
    path         TEXT PRIMARY KEY,
    mtime        REAL NOT NULL,
    artist       TEXT NOT NULL,
    album_artist TEXT NOT NULL,
    album        TEXT NOT NULL,
    title        TEXT NOT NULL,
    track        INTEGER NOT NULL DEFAULT 0,
    hay          TEXT NOT NULL
);
"""


def db_path() -> Path:
    return cache_dir() / "library.db"


def connect() -> sqlite3.Connection:
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute(SCHEMA)
    return con
