from dataclasses import dataclass

from ytmusicapi import YTMusic

_client: YTMusic | None = None


def _yt() -> YTMusic:
    global _client
    if _client is None:
        _client = YTMusic()  # senza login: basta per cercare
    return _client


@dataclass(frozen=True)
class OnlineSong:
    video_id: str
    title: str
    artists: str  # "Gorillaz, De La Soul"
    main_artist: str  # il primo: "Gorillaz"
    album: str
    album_id: str  # serve per recuperare numero di traccia, anno, ecc.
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
    """Tutto quello che serve per scaricare e taggare un brano."""

    video_id: str
    title: str
    artists: str
    album: str
    album_artist: str
    year: str
    number: int  # 0 = sconosciuto
    total: int
    cover_url: str


def _names(artists: list[dict] | None) -> str:
    return ", ".join(a["name"] for a in artists or [] if a.get("name"))


def _cover(thumbnails: list[dict] | None) -> str:
    if not thumbnails:
        return ""
    return max(thumbnails, key=lambda t: t.get("width") or 0).get("url", "")


def search(query: str, albums: int = 6, songs: int = 10) -> tuple[list[OnlineAlbum], list[OnlineSong]]:
    """Cerca su YouTube Music. Bloccante: va chiamata in un thread."""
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
    """Metadati di tutte le tracce di un album. Bloccante."""
    data = _yt().get_album(browse_id)
    album_artist = _names(data.get("artists"))
    cover = _cover(data.get("thumbnails"))
    raw = data.get("tracks") or []

    tracks = []
    for i, t in enumerate(raw, 1):
        if not t.get("videoId"):  # traccia non disponibile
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
    """Un singolo brano: se ha un album, prendo i dati precisi da lì."""
    if song.album_id:
        tracks = album_tracks(song.album_id)
        for t in tracks:
            if t.video_id == song.video_id:
                return [t]
        for t in tracks:  # a volte l'id cambia: ripiego sul titolo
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
