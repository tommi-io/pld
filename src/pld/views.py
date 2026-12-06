"""The library views. Each one is a widget with the same small interface:

    NAME               name used in config.toml (views.enabled)
    LABEL              text of the tab
    LOCAL              True if it is refreshed by the local search
    ONLINE_FALLBACK    (optional, default True) Enter in the search box with no local
                       results goes on to search online
    load(query)        fills the view (only if LOCAL)
    total              how many results it has after load()
    selected_tracks()  the songs under the cursor (for the add / play-next keys)

To add a view: write the class below and put it in AVAILABLE.
"""

from pathlib import Path

from rich.text import Text
from textual.widgets import DataTable, Tree

from . import playlists
from .genre_groups import broad_genre, group_genres
from .library import (
    Album,
    Genre,
    Track,
    album_tracks,
    artist_albums,
    artist_tracks,
    genre_albums,
    genre_tracks,
    search,
    search_albums,
    search_artists,
    search_genres,
)
from .online import OnlineAlbum
from .playlists import PlaylistEntry, PlaylistRef
from .settings import load_settings
from .text import normalize

P = load_settings()[0].colors
G = load_settings()[0].genres


def track_label(track: Track, album_artist: str) -> Text:
    label = f"{track.track:02d}  {track.title}" if track.track else track.title
    if track.artist != album_artist:  # guests, compilations
        label += f"  —  {track.artist}"
    return Text(label)


class LibraryTree(Tree):
    """Base of the tree views: children are loaded the first time a node is opened."""

    NAME = ""
    LABEL = ""
    LOCAL = True
    ONLINE_FALLBACK = True

    def __init__(self, **kwargs) -> None:
        super().__init__(self.LABEL, **kwargs)
        self.show_root = False
        self.total = 0

    def load(self, query: str) -> None:
        raise NotImplementedError

    def selected_tracks(self) -> list[Track]:
        node = self.cursor_node
        data = node.data if node is not None else None
        if isinstance(data, Album):
            return album_tracks(data)
        if isinstance(data, Genre):
            return genre_tracks(data)
        if isinstance(data, Track):
            return [data]
        if isinstance(data, str):  # an artist
            return artist_tracks(data)
        return []

    def on_tree_node_expanded(self, event: Tree.NodeExpanded) -> None:
        node = event.node
        if node.children:
            return  # already loaded
        data = node.data
        if isinstance(data, Album):
            for t in album_tracks(data):
                node.add_leaf(track_label(t, data.artist), data=t)
        elif isinstance(data, Genre):  # checked before str: a Genre is not an artist
            for a in genre_albums(data):
                node.add(Text(f"{a.album}  —  {a.artist}"), data=a)
        elif isinstance(data, str):  # an artist: their albums
            for a in artist_albums(data):
                node.add(Text(a.album), data=a)


class AlbumView(LibraryTree):
    NAME = "album"
    LABEL = "Album"

    def load(self, query: str) -> None:
        self.clear()
        albums = search_albums(query)
        for a in albums:
            self.root.add(Text(f"{a.album}  —  {a.artist}"), data=a)
        self.root.expand()
        self.total = len(albums)
        self.border_title = f"Album ({self.total})"


class ArtistView(LibraryTree):
    NAME = "artist"
    LABEL = "Artists"

    def load(self, query: str) -> None:
        self.clear()
        artists = search_artists(query)
        for name in artists:
            self.root.add(Text(name), data=name)
        self.root.expand()
        self.total = len(artists)
        self.border_title = f"Artists ({self.total})"


class GenreView(LibraryTree):
    NAME = "genre"
    LABEL = "Genres"

    def load(self, query: str) -> None:
        self.clear()
        genres = search_genres(query)
        if G.style == "simple":
            # every group holds all its genres; the search only picks which groups are listed
            shown = {broad_genre(g.name, G.groups) for g in genres}
            genres = [g for g in group_genres(search_genres(""), G.groups) if g.name in shown]
        for g in genres:
            self.root.add(Text(g.name or "(no genre)"), data=g)
        self.root.expand()
        self.total = len(genres)
        self.border_title = f"Genres ({self.total})"


class PlaylistsView(LibraryTree):
    """Playlists (M3U8 files) and their songs. The search box filters playlists by name."""

    NAME = "playlists"
    LABEL = "Playlists"
    ONLINE_FALLBACK = False  # filtering playlists by name must not jump to the online search

    def load(self, query: str) -> None:
        self.clear()
        directory = playlists.playlist_dir()
        words = normalize(query).split()
        names = [
            n for n in playlists.list_playlists(directory) if all(w in normalize(n) for w in words)
        ]
        for name in names:
            count = playlists.count_entries(directory, name)
            self.root.add(Text(f"{name}  ({count})"), data=PlaylistRef(name))
        self.root.expand()
        self.total = len(names)
        self.border_title = f"Playlists ({self.total})"

    def _fill(self, node) -> list:
        """(Re)load the songs of a playlist node. Returns the new children."""
        node.remove_children()
        try:
            tracks = playlists.read_playlist(playlists.playlist_dir(), node.data.name)
        except OSError:  # the file disappeared
            tracks = []
        for i, track in enumerate(tracks):
            exists = Path(track.path).exists()
            label = f"{i + 1:02d}  {track.artist} — {track.title}"
            if not exists:
                label += "  (missing file)"
            node.add_leaf(
                Text(label, style="" if exists else P.muted),
                data=PlaylistEntry(node.data.name, i, track),
            )
        node.set_label(Text(f"{node.data.name}  ({len(tracks)})"))
        return list(node.children)

    def reload_playlist(self, node, select_index: int | None = None) -> None:
        """Refresh one playlist after a change and put the cursor back on a song (or the playlist)."""
        children = self._fill(node)
        if select_index is not None and children:
            self.move_cursor(children[min(select_index, len(children) - 1)])
        else:
            self.move_cursor(node)

    def on_tree_node_expanded(self, event: Tree.NodeExpanded) -> None:
        # the base class also receives this event and ignores playlist nodes
        node = event.node
        if isinstance(node.data, PlaylistRef) and not node.children:
            self._fill(node)

    def selected_tracks(self) -> list[Track]:
        node = self.cursor_node
        data = node.data if node is not None else None
        if isinstance(data, PlaylistRef):
            try:
                tracks = playlists.read_playlist(playlists.playlist_dir(), data.name)
            except OSError:
                return []
        elif isinstance(data, PlaylistEntry):
            tracks = [data.track]
        else:
            return []
        return [t for t in tracks if Path(t.path).exists()]  # missing files can't be played


class SongsView(DataTable):
    """Every matching song. Building table rows is the slow part (the query is fast), so the
    rows are added a page at a time: the first page on load, the next ones while you scroll."""

    NAME = "all"
    LABEL = "Songs"
    LOCAL = True
    PAGE = 300  # rows added at a time
    MARGIN = 50  # add the next page when the cursor or the scroll gets this close to the end

    def __init__(self, **kwargs) -> None:
        super().__init__(cursor_type="row", **kwargs)
        self.tracks: list[Track] = []  # all the matches; rows exist for the first row_count
        self.total = 0
        self._loaded_query: str | None = None  # None: (re)load on the next load()

    def load(self, query: str) -> None:
        if query == self._loaded_query:
            return  # same search (for example a tab switch): the rows are already right
        if not self.columns:
            self.add_columns("Title", "Album", "Artist")
        self.clear()  # clears the rows, keeps the columns
        self.tracks = search(query, limit=None)
        self.total = len(self.tracks)
        self._loaded_query = query
        self.load_more()

    def forget(self) -> None:
        """The library changed: reload on the next load(), even for the same search."""
        self._loaded_query = None

    def load_more(self, everything: bool = False) -> None:
        start = self.row_count
        end = self.total if everything else min(start + self.PAGE, self.total)
        if end > start:
            self.add_rows(
                (Text(t.title), Text(t.album), Text(t.artist)) for t in self.tracks[start:end]
            )
        shown = self.row_count
        self.border_title = (
            f"Songs ({self.total})" if shown == self.total else f"Songs ({shown} of {self.total})"
        )

    def _near_the_end(self, row: int) -> None:
        if self.row_count < self.total and row >= self.row_count - self.MARGIN:
            self.load_more()

    def on_data_table_row_highlighted(self, event: DataTable.RowHighlighted) -> None:
        self._near_the_end(event.cursor_row)  # cursor keys, Page Down...

    def watch_scroll_y(self, old_value: float, new_value: float) -> None:
        super().watch_scroll_y(old_value, new_value)
        if new_value >= self.max_scroll_y - self.MARGIN:  # mouse wheel, scrollbar
            self.call_later(self._near_the_end, self.row_count)

    def selected_tracks(self) -> list[Track]:
        if not self.tracks:
            return []
        return [self.tracks[self.cursor_row]]


class OnlineView(DataTable):
    NAME = "online"
    LABEL = "Online"
    LOCAL = False  # only updated by a network search

    def __init__(self, **kwargs) -> None:
        super().__init__(cursor_type="row", **kwargs)
        self.items: list = []  # OnlineAlbum and OnlineSong

    def on_mount(self) -> None:
        self._ensure_columns()
        self.border_title = "Online"

    def _ensure_columns(self) -> None:
        if not self.columns:
            self.add_columns("Type", "Title", "Artist", "Album / year")

    def set_results(self, items: list) -> None:
        self._ensure_columns()
        self.clear()
        self.items = items
        for item in items:
            if isinstance(item, OnlineAlbum):
                row = ("Album", item.title, item.artists, item.year)
            else:
                row = ("Song", item.title, item.artists, item.album)
            self.add_row(*(Text(cell) for cell in row))
        self.border_title = f"Online ({len(items)})"

    def selected_tracks(self) -> list[Track]:
        return []  # Enter downloads here: there are no local songs to queue


AVAILABLE = {
    cls.NAME: cls for cls in (AlbumView, ArtistView, GenreView, PlaylistsView, SongsView, OnlineView)
}
