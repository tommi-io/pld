from pathlib import Path

from audio import make_mp3
from pld import downloader
from pld.genres import read_genre
from pld.online import TrackInfo


def _track(title="Song", album="Album", genre=""):
    return TrackInfo(
        video_id=f"id-{title}", title=title, artists="Art", album=album, album_artist="Art",
        year="", number=1, total=2, cover_url="", genre=genre,
    )


def test_tag_mp3_writes_genre(tmp_path):
    p = make_mp3(tmp_path / "a.mp3")
    downloader._tag_mp3(p, _track(genre="Big Beat"), None)
    assert read_genre(p) == "Big Beat"
    q = make_mp3(tmp_path / "b.mp3")
    downloader._tag_mp3(q, _track(), None)
    assert read_genre(q) == ""


def _fake_fetch(monkeypatch, genres=True):
    monkeypatch.setattr(downloader.D, "format", "mp3")
    monkeypatch.setattr(downloader.D, "genres", genres, raising=False)

    def fetch(t, tmp: Path) -> Path:
        return make_mp3(tmp / f"{t.video_id}.mp3")

    monkeypatch.setattr(downloader, "_fetch_audio", fetch)


def test_genre_looked_up_once_per_album(monkeypatch, tmp_path):
    _fake_fetch(monkeypatch)
    calls = []

    def album_genre(artist, album):
        calls.append((artist, album))
        return "Trip Hop", "album"

    monkeypatch.setattr(downloader, "album_genre", album_genre)
    done, errors = downloader.download_tracks(
        [_track("One"), _track("Two")], tmp_path, progress=lambda *a: None
    )
    assert (done, errors) == (2, [])
    assert calls == [("Art", "Album")]
    for title in ("One", "Two"):
        assert read_genre(tmp_path / "Art" / "Album" / f"{title}.mp3") == "Trip Hop"


def test_genre_lookup_failure_does_not_block_download(monkeypatch, tmp_path):
    _fake_fetch(monkeypatch)

    def album_genre(artist, album):
        raise RuntimeError("boom")

    monkeypatch.setattr(downloader, "album_genre", album_genre)
    done, errors = downloader.download_tracks([_track("One")], tmp_path, progress=lambda *a: None)
    assert (done, errors) == (1, [])
    assert read_genre(tmp_path / "Art" / "Album" / "One.mp3") == ""


def test_download_skips_genre_when_off(monkeypatch, tmp_path):
    _fake_fetch(monkeypatch, genres=False)
    calls = []
    monkeypatch.setattr(downloader, "album_genre", lambda *key: calls.append(key) or ("Funk", "album"))
    done, errors = downloader.download_tracks([_track("One")], tmp_path, progress=lambda *a: None)
    assert (done, errors) == (1, [])
    assert calls == []
    assert read_genre(tmp_path / "Art" / "Album" / "One.mp3") == ""
