from typing import NamedTuple

from .db import connect
from .text import normalize


class Track(NamedTuple):
    path: str
    artist: str
    album: str
    track: int
    title: str


class Album(NamedTuple):
    artist: str  # the album's artist, not the single song's
    album: str


class Genre(NamedTuple):
    name: str  # "" = the songs without a genre
    members: tuple[str, ...] = ()  # the specific genres a broad one stands for; () = just name

    @property
    def specific(self) -> tuple[str, ...]:
        return self.members or (self.name,)


def _like(word: str) -> str:
    # % and _ are wildcards in LIKE: escape them
    escaped = word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _where(query: str) -> tuple[str, list[str]]:
    words = normalize(query).split()
    if not words:
        return "", []
    clause = " WHERE " + " AND ".join("hay LIKE ? ESCAPE '\\'" for _ in words)
    return clause, [_like(w) for w in words]


def _rows(sql: str, params: list | tuple = ()) -> list[tuple]:
    con = connect()
    try:
        return con.execute(sql, params).fetchall()
    finally:
        con.close()


def search(query: str, limit: int | None = 50) -> list[Track]:
    where, params = _where(query)
    sql = (
        "SELECT path, artist, album, track, title FROM tracks"
        + where
        + " ORDER BY artist COLLATE NOCASE, album COLLATE NOCASE, track, title"
    )
    if limit is not None:
        sql += " LIMIT ?"
        params = [*params, limit]
    return [Track(*row) for row in _rows(sql, params)]


def search_albums(query: str) -> list[Album]:
    where, params = _where(query)
    sql = (
        "SELECT album_artist, album FROM tracks"
        + where
        + " GROUP BY album_artist, album"
        + " ORDER BY album_artist COLLATE NOCASE, album COLLATE NOCASE"
    )
    return [Album(*row) for row in _rows(sql, params)]


def search_artists(query: str) -> list[str]:
    where, params = _where(query)
    sql = (
        "SELECT DISTINCT album_artist FROM tracks"
        + where
        + " ORDER BY album_artist COLLATE NOCASE"
    )
    return [row[0] for row in _rows(sql, params)]


def artist_albums(artist: str) -> list[Album]:
    rows = _rows(
        "SELECT DISTINCT album FROM tracks WHERE album_artist = ?"
        " ORDER BY album COLLATE NOCASE",
        [artist],
    )
    return [Album(artist, row[0]) for row in rows]


def album_tracks(album: Album) -> list[Track]:
    rows = _rows(
        "SELECT path, artist, album, track, title FROM tracks"
        " WHERE album_artist = ? AND album = ? ORDER BY track, title",
        [album.artist, album.album],
    )
    return [Track(*row) for row in rows]


def artist_tracks(artist: str) -> list[Track]:
    rows = _rows(
        "SELECT path, artist, album, track, title FROM tracks"
        " WHERE album_artist = ? ORDER BY album COLLATE NOCASE, track, title",
        [artist],
    )
    return [Track(*row) for row in rows]


def search_genres(query: str) -> list[Genre]:
    """Genres of the songs matching the query, alphabetical; no genre last."""
    where, params = _where(query)
    sql = (
        "SELECT DISTINCT genre FROM tracks"
        + where
        + " ORDER BY genre = '', genre COLLATE NOCASE"
    )
    return [Genre(row[0]) for row in _rows(sql, params)]


def _in(genre: Genre) -> tuple[str, list[str]]:
    """'genre IN (?, ?)' for the specific genres a Genre stands for."""
    names = list(genre.specific)
    return "genre IN (" + ", ".join("?" for _ in names) + ")", names


def genre_albums(genre: Genre) -> list[Album]:
    clause, params = _in(genre)
    rows = _rows(
        f"SELECT DISTINCT album_artist, album FROM tracks WHERE {clause}"
        " ORDER BY album_artist COLLATE NOCASE, album COLLATE NOCASE",
        params,
    )
    return [Album(*row) for row in rows]


def genre_tracks(genre: Genre) -> list[Track]:
    clause, params = _in(genre)
    rows = _rows(
        f"SELECT path, artist, album, track, title FROM tracks WHERE {clause}"
        " ORDER BY album_artist COLLATE NOCASE, album COLLATE NOCASE, track, title",
        params,
    )
    return [Track(*row) for row in rows]
