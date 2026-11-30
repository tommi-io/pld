"""Le viste della libreria. Ognuna è un widget con la stessa piccola interfaccia:

    NAME             nome usato in config.toml (views.enabled)
    LABEL            testo della scheda
    LOCAL            True se si aggiorna con la ricerca locale
    load(query)      riempie la vista (solo se LOCAL)
    total            quanti risultati ha dopo load()
    selected_tracks()  i brani sotto il cursore (per i tasti a / A)

Per aggiungere una vista: scrivi la classe qui sotto e inseriscila in AVAILABLE.
"""

from rich.text import Text
from textual.widgets import DataTable, Tree

from .library import (
    Album,
    Track,
    album_tracks,
    artist_albums,
    artist_tracks,
    search,
    search_albums,
    search_artists,
)
from .online import OnlineAlbum


def track_label(track: Track, album_artist: str) -> Text:
    label = f"{track.track:02d}  {track.title}" if track.track else track.title
    if track.artist != album_artist:  # ospiti, compilation
        label += f"  —  {track.artist}"
    return Text(label)


class LibraryTree(Tree):
    """Base delle viste ad albero: i figli si caricano alla prima apertura."""

    NAME = ""
    LABEL = ""
    LOCAL = True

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
        if isinstance(data, Track):
            return [data]
        if isinstance(data, str):  # un artista
            return artist_tracks(data)
        return []

    def on_tree_node_expanded(self, event: Tree.NodeExpanded) -> None:
        node = event.node
        if node.children:
            return  # già caricato
        data = node.data
        if isinstance(data, Album):
            for t in album_tracks(data):
                node.add_leaf(track_label(t, data.artist), data=t)
        elif isinstance(data, str):  # un artista: i suoi album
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
    LABEL = "Artisti"

    def load(self, query: str) -> None:
        self.clear()
        artists = search_artists(query)
        for name in artists:
            self.root.add(Text(name), data=name)
        self.root.expand()
        self.total = len(artists)
        self.border_title = f"Artisti ({self.total})"


class SongsView(DataTable):
    NAME = "all"
    LABEL = "Brani"
    LOCAL = True

    def __init__(self, **kwargs) -> None:
        super().__init__(cursor_type="row", **kwargs)
        self.tracks: list[Track] = []
        self.total = 0

    def load(self, query: str) -> None:
        if not self.columns:
            self.add_columns("Titolo", "Album", "Artista")
        self.clear()  # svuota le righe, tiene le colonne
        self.tracks = search(query, limit=None)
        self.add_rows((Text(t.title), Text(t.album), Text(t.artist)) for t in self.tracks)
        self.total = len(self.tracks)
        self.border_title = f"Brani ({self.total})"

    def selected_tracks(self) -> list[Track]:
        if not self.tracks:
            return []
        return [self.tracks[self.cursor_row]]


class OnlineView(DataTable):
    NAME = "online"
    LABEL = "Online"
    LOCAL = False  # si aggiorna solo con una ricerca di rete

    def __init__(self, **kwargs) -> None:
        super().__init__(cursor_type="row", **kwargs)
        self.items: list = []  # OnlineAlbum e OnlineSong

    def on_mount(self) -> None:
        self._ensure_columns()
        self.border_title = "Online"

    def _ensure_columns(self) -> None:
        if not self.columns:
            self.add_columns("Tipo", "Titolo", "Artista", "Album / anno")

    def set_results(self, items: list) -> None:
        self._ensure_columns()
        self.clear()
        self.items = items
        for item in items:
            if isinstance(item, OnlineAlbum):
                row = ("Album", item.title, item.artists, item.year)
            else:
                row = ("Brano", item.title, item.artists, item.album)
            self.add_row(*(Text(cell) for cell in row))
        self.border_title = f"Online ({len(items)})"

    def selected_tracks(self) -> list[Track]:
        return []  # qui Invio scarica: non ci sono brani locali da accodare


AVAILABLE = {cls.NAME: cls for cls in (AlbumView, ArtistView, SongsView, OnlineView)}
