import asyncio

import pytest
from mutagen.easyid3 import EasyID3
from textual.app import App

from audio import make_mp3
from pld.genres import write_genre
from pld.library import Album, Genre, genre_albums, genre_tracks, search_genres
from pld.scanner import scan
from pld.views import AVAILABLE, GenreView


def _song(music, artist, album, title, genre="", track=0):
    p = make_mp3(music / artist / album / f"{title}.mp3")
    tags = EasyID3()
    tags["artist"] = artist
    tags["album"] = album
    tags["title"] = title
    if track:
        tags["tracknumber"] = str(track)
    tags.save(p)
    if genre:
        write_genre(p, genre)
    return p


@pytest.fixture
def music(tmp_path):
    return tmp_path / "music"


def test_search_genres_sorted_no_genre_last(music):
    _song(music, "Zed", "Z", "one", "rock")
    _song(music, "Fat", "F", "two", "Big Beat")
    _song(music, "Nob", "N", "three")
    scan(music)
    assert search_genres("") == [Genre("Big Beat"), Genre("rock"), Genre("")]


def test_search_genres_filters_by_query(music):
    _song(music, "Zed", "Z", "one", "rock")
    _song(music, "Fat", "F", "Praise You", "Big Beat")
    scan(music)
    assert search_genres("praise") == [Genre("Big Beat")]


def test_genre_tracks_order(music):
    _song(music, "Bee", "B", "b2", "Funk", track=2)
    _song(music, "Bee", "B", "b1", "Funk", track=1)
    _song(music, "Aye", "A", "a1", "Funk", track=1)
    _song(music, "Aye", "A", "other", "Soul", track=2)
    scan(music)
    assert [t.title for t in genre_tracks(Genre("Funk"))] == ["a1", "b1", "b2"]


def test_album_under_each_of_its_genres(music):
    _song(music, "Aye", "A", "one", "Funk")
    _song(music, "Aye", "A", "two", "Soul")
    scan(music)
    assert genre_albums(Genre("Funk")) == [Album("Aye", "A")]
    assert genre_albums(Genre("Soul")) == [Album("Aye", "A")]


def test_genre_view_registered():
    assert AVAILABLE["genre"] is GenreView
    assert GenreView.LABEL == "Genres"


class _App(App):
    def compose(self):
        yield GenreView()


def _run(scenario):
    async def main():
        app = _App()
        async with app.run_test() as pilot:
            view = app.query_one(GenreView)
            await scenario(view, pilot)

    asyncio.run(asyncio.wait_for(main(), timeout=30))


def test_genre_view_tree(music):
    _song(music, "Artist", "Album", "one", "Funk")
    _song(music, "Other", "Disc", "two", "Soul")
    scan(music)

    async def scenario(view, pilot):
        view.load("")
        await pilot.pause()
        genres = view.root.children
        assert [str(n.label) for n in genres] == ["Funk", "Soul"]
        assert view.total == 2
        assert view.border_title == "Genres (2)"
        genres[0].expand()
        await pilot.pause()
        assert [str(n.label) for n in genres[0].children] == ["Album  —  Artist"]
        assert genres[0].children[0].data == Album("Artist", "Album")
        view.move_cursor(genres[0])
        assert view.selected_tracks() == genre_tracks(Genre("Funk"))

    _run(scenario)


def test_no_genre_node_last_and_selectable(music):
    _song(music, "Artist", "Album", "one", "Funk")
    untagged = _song(music, "Other", "Disc", "two")
    scan(music)

    async def scenario(view, pilot):
        view.load("")
        await pilot.pause()
        last = view.root.children[-1]
        assert str(last.label) == "(no genre)"
        view.move_cursor(last)
        assert [t.path for t in view.selected_tracks()] == [str(untagged)]

    _run(scenario)


def test_genre_view_empty_search(music):
    _song(music, "Artist", "Album", "one", "Funk")
    scan(music)

    async def scenario(view, pilot):
        view.load("zzzz")
        await pilot.pause()
        assert len(view.root.children) == 0
        assert view.total == 0

    _run(scenario)


# --- simple style ---
from types import SimpleNamespace

from pld import views


def _style(monkeypatch, style, groups=None):
    monkeypatch.setattr(views, "G", SimpleNamespace(style=style, groups=groups or {}))


def test_genre_queries_take_members(music):
    _song(music, "Aye", "A", "one", "Classic Rock")
    _song(music, "Bee", "B", "two", "Progressive Rock")
    _song(music, "Cee", "C", "three", "Jazz")
    scan(music)
    rock = Genre("Rock", ("Classic Rock", "Progressive Rock"))
    assert [t.title for t in genre_tracks(rock)] == ["one", "two"]
    assert genre_albums(rock) == [Album("Aye", "A"), Album("Bee", "B")]


def test_simple_view_groups(music, monkeypatch):
    _style(monkeypatch, "simple")
    _song(music, "Fat", "F", "one", "Big Beat")
    _song(music, "Pin", "P", "two", "Progressive Rock")
    _song(music, "Nob", "N", "three")
    scan(music)

    async def scenario(view, pilot):
        view.load("")
        await pilot.pause()
        assert [str(n.label) for n in view.root.children] == ["Electronic", "Rock", "(no genre)"]
        assert view.border_title == "Genres (3)"

    _run(scenario)


def test_simple_view_search_and_selection(music, monkeypatch):
    _style(monkeypatch, "simple")
    _song(music, "Fat", "F", "Praise You", "Big Beat")
    _song(music, "Daf", "D", "Other", "House")
    _song(music, "Roc", "R", "Rocky", "Rock")
    scan(music)

    async def scenario(view, pilot):
        view.load("praise")
        await pilot.pause()
        nodes = view.root.children
        assert [str(n.label) for n in nodes] == ["Electronic"]
        view.move_cursor(nodes[0])
        assert sorted(t.title for t in view.selected_tracks()) == ["Other", "Praise You"]

    _run(scenario)


def test_simple_view_uses_overrides(music, monkeypatch):
    _style(monkeypatch, "simple", {"big beat": "Dance"})
    _song(music, "Fat", "F", "one", "Big Beat")
    scan(music)

    async def scenario(view, pilot):
        view.load("")
        await pilot.pause()
        assert [str(n.label) for n in view.root.children] == ["Dance"]

    _run(scenario)


def test_specific_view_unchanged(music, monkeypatch):
    _style(monkeypatch, "specific")
    _song(music, "Fat", "F", "one", "Big Beat")
    scan(music)

    async def scenario(view, pilot):
        view.load("")
        await pilot.pause()
        assert [str(n.label) for n in view.root.children] == ["Big Beat"]

    _run(scenario)
