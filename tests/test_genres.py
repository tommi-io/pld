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
