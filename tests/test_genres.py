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


# --- review fixes ---
from mutagen.id3 import ID3, TIT2, TMOO, TPE1, TSOP


def _v24(path):
    make_mp3(path)
    tags = ID3()
    tags.add(TIT2(encoding=3, text=["Song"]))
    tags.add(TPE1(encoding=3, text=["A", "B"]))
    tags.add(TSOP(encoding=3, text=["A, The"]))
    tags.add(TMOO(encoding=3, text=["Calm"]))
    tags.save(path, v2_version=4)
    return path


def test_write_genre_keeps_v24_tags(tmp_path):
    p = _v24(tmp_path / "a.mp3")
    write_genre(p, "Rock")
    write_genre(p, "")
    tags = ID3(p)
    assert tags.version[:2] == (2, 4)
    assert tags["TPE1"].text == ["A", "B"]
    assert tags["TSOP"].text == ["A, The"]
    assert tags["TMOO"].text == ["Calm"]


def test_removing_absent_genre_does_not_save(tmp_path):
    p = _v24(tmp_path / "a.mp3")
    before = p.read_bytes()
    write_genre(p, "")
    assert p.read_bytes() == before


def test_undo_leaves_genres_changed_by_hand(music):
    x = _song(music, "Art", "A", "one")
    y = _song(music, "Art", "A", "two")
    scan(music)
    genres.apply([genres.Row("Funk", "Art", "A", "album")], music)
    write_genre(y, "Krautrock")
    assert genres.undo(music) == (1, 1)
    assert read_genre(x) == ""
    assert read_genre(y) == "Krautrock"


def test_undo_keeps_log_for_missing_files(music):
    x = _song(music, "Art", "A", "one")
    y = _song(music, "Art", "A", "two")
    scan(music)
    genres.apply([genres.Row("Funk", "Art", "A", "album")], music)
    data = y.read_bytes()
    y.unlink()
    assert genres.undo(music) == (1, 1)
    y.write_bytes(data)  # back again (e.g. the sync put it back)
    assert genres.undo(music) == (1, 0)
    assert read_genre(y) == ""
    assert not genres.undo_path().exists()


def test_damaged_undo_log_is_not_treated_as_empty(music):
    _song(music, "Art", "A", "one")
    scan(music)
    genres.undo_path().parent.mkdir(parents=True, exist_ok=True)
    genres.undo_path().write_text('{"broken', encoding="utf-8")
    with pytest.raises(ValueError, match="damaged"):
        genres.undo(music)
    with pytest.raises(ValueError, match="damaged"):
        genres.apply([genres.Row("Funk", "Art", "A", "album")], music)
    assert genres.undo_path().read_text(encoding="utf-8") == '{"broken'


def test_preview_with_spaces_instead_of_tabs_is_refused(tmp_path):
    path = tmp_path / "p.tsv"
    path.write_text("# header\nFunk    Art    A    album\n", encoding="utf-8")
    with pytest.raises(ValueError, match="line 2"):
        genres.read_preview(path)


def test_unmatched_rows_are_reported(music):
    _song(music, "Art", "A", "one")
    scan(music)
    rows = [genres.Row("Funk", "Art", "A", "album"), genres.Row("Jazz", "Art", "Renamed", "album"),
            genres.Row("", "Art", "Gone", "not found")]
    assert genres.unmatched(rows) == [genres.Row("Jazz", "Art", "Renamed", "album")]


def test_migration_keeps_index_and_rereads_tags(tmp_path):
    db.db_path().unlink(missing_ok=True)
    db.db_path().parent.mkdir(parents=True, exist_ok=True)
    old = sqlite3.connect(db.db_path())
    old.execute(
        "CREATE TABLE tracks (path TEXT PRIMARY KEY, mtime REAL NOT NULL, artist TEXT NOT NULL,"
        " album_artist TEXT NOT NULL, album TEXT NOT NULL, title TEXT NOT NULL,"
        " track INTEGER NOT NULL DEFAULT 0, hay TEXT NOT NULL)"
    )
    old.execute("INSERT INTO tracks VALUES ('x.mp3', 5, 'a', 'a', 'b', 't', 1, 'h')")
    old.commit()
    old.close()
    con = db.connect()
    assert con.execute("SELECT path, mtime, genre FROM tracks").fetchall() == [("x.mp3", 0, "")]
    con.close()
    db.connect().close()  # a second connect finds the column already there


def test_cli_apply_refuses_broken_preview(music, capsys):
    import pld

    x = _song(music, "Art", "A", "one")
    scan(music)
    genres.preview_path().write_text("Funk    Art    A    album\n", encoding="utf-8")
    pld.run_genres("apply", music)
    assert "TABs" in capsys.readouterr().out
    assert read_genre(x) == ""


def test_cli_apply_reports_unmatched_rows(music, capsys):
    import pld

    _song(music, "Art", "A", "one")
    scan(music)
    genres.write_preview([genres.Row("Funk", "Art", "A", "album"), genres.Row("Jazz", "Art", "Renamed", "album")])
    pld.run_genres("apply", music)
    out = capsys.readouterr().out
    assert "1 files" in out
    assert "Art — Renamed" in out


def test_preview_rerun_keeps_rows_and_retries_errors(music):
    _song(music, "Art", "A", "one")
    _song(music, "Art", "B", "two")
    _song(music, "Art", "C", "three")
    scan(music)
    genres.write_preview([
        genres.Row("Krautrock", "Art", "A", "album"),  # edited by the user
        genres.Row("", "Art", "B", "error"),
        genres.Row("", "Art", "C", "not found"),
    ])
    asked = []

    def lookup(artist, album):
        asked.append(album)
        return "Funk", "album"

    rows = genres.build_preview(music, lookup=lookup, previous=genres.read_preview())
    assert asked == ["B"]
    assert rows == [
        genres.Row("Krautrock", "Art", "A", "album"),
        genres.Row("Funk", "Art", "B", "album"),
        genres.Row("", "Art", "C", "not found"),
    ]
