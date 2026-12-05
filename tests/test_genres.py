import sqlite3

from mutagen.easyid3 import EasyID3

from audio import make_mp3
from pld import db
from pld.genres import read_genre, write_genre
from pld.scanner import scan


def test_write_then_read_genre(tmp_path):
    p = make_mp3(tmp_path / "a.mp3")
    assert read_genre(p) == ""
    write_genre(p, "Big Beat")
    assert read_genre(p) == "Big Beat"
    write_genre(p, "")
    assert read_genre(p) == ""


def test_write_genre_keeps_other_tags(tmp_path):
    p = make_mp3(tmp_path / "a.mp3")
    tags = EasyID3()
    tags["title"] = "Song"
    tags["artist"] = "Someone"
    tags.save(p)
    write_genre(p, "Soul")
    tags = EasyID3(p)
    assert tags["title"] == ["Song"]
    assert tags["artist"] == ["Someone"]


def test_scan_indexes_genre(tmp_path):
    p = make_mp3(tmp_path / "music" / "Artist" / "Album" / "song.mp3")
    write_genre(p, "Trip Hop")
    scan(tmp_path / "music")
    con = db.connect()
    rows = con.execute("SELECT genre FROM tracks WHERE path = ?", (str(p),)).fetchall()
    con.close()
    assert rows == [("Trip Hop",)]


def test_old_index_is_migrated(tmp_path):
    db.db_path().unlink(missing_ok=True)
    db.db_path().parent.mkdir(parents=True, exist_ok=True)
    old = sqlite3.connect(db.db_path())
    old.execute(
        "CREATE TABLE tracks (path TEXT PRIMARY KEY, mtime REAL NOT NULL, artist TEXT NOT NULL,"
        " album_artist TEXT NOT NULL, album TEXT NOT NULL, title TEXT NOT NULL,"
        " track INTEGER NOT NULL DEFAULT 0, hay TEXT NOT NULL)"
    )
    old.execute("INSERT INTO tracks VALUES ('x.mp3', 1, 'a', 'a', 'b', 't', 1, 'h')")
    old.commit()
    old.close()

    p = make_mp3(tmp_path / "music" / "A" / "B" / "s.mp3")
    scan(tmp_path / "music")
    con = db.connect()
    columns = [row[1] for row in con.execute("PRAGMA table_info(tracks)")]
    rows = con.execute("SELECT path, genre FROM tracks").fetchall()
    con.close()
    assert "genre" in columns
    assert rows == [(str(p), "")]


# --- preview, apply, undo ---
import pytest

from pld import genres


def _song(music, artist, album, title, genre="", album_tag=None):
    p = make_mp3(music / artist / (album_tag or album).replace("\t", " ") / f"{title}.mp3")
    tags = EasyID3()
    tags["artist"] = artist
    tags["album"] = album_tag or album
    tags["title"] = title
    tags.save(p)
    if genre:
        write_genre(p, genre)
    return p


@pytest.fixture
def music(tmp_path):
    genres.undo_path().unlink(missing_ok=True)
    return tmp_path / "music"


def _lookup(table):
    return lambda artist, album: table.get((artist, album), ("", "not found"))


def test_preview_lists_only_albums_missing_genre(music):
    _song(music, "Art", "A", "one")
    _song(music, "Art", "B", "two", genre="Soul")
    scan(music)
    rows = genres.build_preview(music, lookup=_lookup({("Art", "A"): ("Funk", "album")}))
    assert rows == [genres.Row("Funk", "Art", "A", "album")]


def test_preview_roundtrip(tmp_path):
    rows = [genres.Row("Funk", "Art", "A", "album"), genres.Row("", "Art", "B", "not found")]
    path = tmp_path / "p.tsv"
    genres.write_preview(rows, path)
    assert path.read_text(encoding="utf-8").startswith("#")
    assert genres.read_preview(path) == rows


def test_preview_survives_tabs_in_names(music, tmp_path):
    p = _song(music, "Art", "", "one", album_tag="A\tB")
    scan(music)
    rows = genres.build_preview(music, lookup=_lookup({("Art", "A B"): ("Funk", "album")}))
    path = tmp_path / "p.tsv"
    genres.write_preview(rows, path)
    assert genres.read_preview(path) == [genres.Row("Funk", "Art", "A B", "album")]
    genres.apply(genres.read_preview(path), music)
    assert read_genre(p) == "Funk"


def test_apply_writes_and_keeps_existing(music):
    tagged = _song(music, "Art", "A", "one", genre="Soul")
    untagged = _song(music, "Art", "A", "two")
    scan(music)
    assert genres.apply([genres.Row("Funk", "Art", "A", "album")], music) == (1, 0)
    assert read_genre(untagged) == "Funk"
    assert read_genre(tagged) == "Soul"


def test_apply_skips_blank_and_missing_lines(music):
    a = _song(music, "Art", "A", "one")
    b = _song(music, "Art", "B", "two")
    scan(music)
    assert genres.apply([genres.Row("", "Art", "A", "not found")], music) == (0, 0)
    assert read_genre(a) == "" and read_genre(b) == ""


def test_apply_twice_undo_restores_original(music):
    x = _song(music, "Art", "A", "one")
    scan(music)
    genres.apply([genres.Row("Funk", "Art", "A", "album")], music)
    write_genre(x, "")
    scan(music)
    genres.apply([genres.Row("Jazz", "Art", "A", "album")], music)
    assert read_genre(x) == "Jazz"
    assert genres.undo(music) == (1, 0)
    assert read_genre(x) == ""
    assert not genres.undo_path().exists()


def test_undo_restores_files_written(music):
    x = _song(music, "Art", "A", "one")
    y = _song(music, "Art", "A", "two")
    scan(music)
    genres.apply([genres.Row("Funk", "Art", "A", "album")], music)
    assert genres.undo(music) == (2, 0)
    assert read_genre(x) == "" and read_genre(y) == ""


def test_apply_skips_missing_file(music):
    gone = _song(music, "Art", "A", "one")
    kept = _song(music, "Art", "A", "two")
    scan(music)
    gone.unlink()
    assert genres.apply([genres.Row("Funk", "Art", "A", "album")], music) == (1, 1)
    assert read_genre(kept) == "Funk"


def test_undo_without_log(music):
    assert genres.undo(music) == (0, 0)
