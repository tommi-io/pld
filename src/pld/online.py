from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ytmusicapi import YTMusic

_client: "YTMusic | None" = None


def _yt() -> "YTMusic":
    global _client
    if _client is None:
        # imported here, not at the top: ytmusicapi is slow to load and only the online view needs it
        from ytmusicapi import YTMusic

        _client = YTMusic()  # no login: enough for searching
    return _client


@dataclass(frozen=True)
class OnlineSong:
    video_id: str
    title: str
    artists: str  # "Gorillaz, De La Soul"
    main_artist: str  # the first one: "Gorillaz"
    album: str
    album_id: str  # used to fetch track number, year, etc.
    cover_url: str
    duration: str


@dataclass(frozen=True)
class OnlineAlbum:
    browse_id: str
    title: str
    artists: str
    year: str


@dataclass(frozen=True)
class TrackInfo:
    """Everything needed to download and tag a song."""

    video_id: str
    title: str
    artists: str
    album: str
    album_artist: str
    year: str
    number: int  # 0 = unknown
    total: int
    cover_url: str
    genre: str = ""  # filled in by the downloader, from MusicBrainz


def _names(artists: list[dict] | None) -> str:
    return ", ".join(a["name"] for a in artists or [] if a.get("name"))


def _cover(thumbnails: list[dict] | None) -> str:
    if not thumbnails:
        return ""
    return max(thumbnails, key=lambda t: t.get("width") or 0).get("url", "")


def search(query: str, albums: int = 6, songs: int = 10) -> tuple[list[OnlineAlbum], list[OnlineSong]]:
    """Search YouTube Music. Blocking: call it in a thread."""
    yt = _yt()

    found_albums = [
        OnlineAlbum(
            browse_id=r["browseId"],
            title=r.get("title", ""),
            artists=_names(r.get("artists")),
            year=str(r.get("year") or ""),
        )
        for r in yt.search(query, filter="albums", limit=albums)
        if r.get("browseId")
    ]

    found_songs = []
    for r in yt.search(query, filter="songs", limit=songs):
        if not r.get("videoId"):
            continue
        artists = r.get("artists") or []
        album = r.get("album") or {}
        found_songs.append(
            OnlineSong(
                video_id=r["videoId"],
                title=r.get("title", ""),
                artists=_names(artists),
                main_artist=artists[0].get("name", "") if artists else "",
                album=album.get("name", ""),
                album_id=album.get("id") or "",
                cover_url=_cover(r.get("thumbnails")),
                duration=r.get("duration") or "",
            )
        )
    return found_albums, found_songs


def album_tracks(browse_id: str) -> list[TrackInfo]:
    """Metadata of every track of an album. Blocking."""
    data = _yt().get_album(browse_id)
    album_artist = _names(data.get("artists"))
    cover = _cover(data.get("thumbnails"))
    raw = data.get("tracks") or []

    tracks = []
    for i, t in enumerate(raw, 1):
        if not t.get("videoId"):  # track not available
            continue
        tracks.append(
            TrackInfo(
                video_id=t["videoId"],
                title=t.get("title", ""),
                artists=_names(t.get("artists")) or album_artist,
                album=data.get("title", ""),
                album_artist=album_artist,
                year=str(data.get("year") or ""),
                number=int(t.get("trackNumber") or i),
                total=len(raw),
                cover_url=cover,
            )
        )
    return tracks


def song_info(song: OnlineSong) -> list[TrackInfo]:
    """A single song: if it has an album, take the exact data from there."""
    if song.album_id:
        tracks = album_tracks(song.album_id)
        for t in tracks:
            if t.video_id == song.video_id:
                return [t]
        for t in tracks:  # sometimes the id changes: fall back on the title
            if t.title.lower() == song.title.lower():
                return [t]
    return [
        TrackInfo(
            video_id=song.video_id,
            title=song.title,
            artists=song.artists,
            album=song.album or "Singles",
            album_artist=song.main_artist or song.artists,
            year="",
            number=0,
            total=0,
            cover_url=song.cover_url,
        )
    ]
