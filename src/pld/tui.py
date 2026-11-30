import asyncio
import shutil
import threading
from pathlib import Path

from rich.markup import escape
from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.color import Color
from textual.containers import Horizontal, Vertical
from textual.theme import Theme
from textual.timer import Timer
from textual.widgets import DataTable, Input, Tree

from . import config, downloader, online
from .keys import display_key, types_text
from .library import Track
from .notify import Notifier
from .player import Player
from .scanner import scan
from .settings import load_settings
from .views import AVAILABLE, OnlineView
from .widgets import HelpPane, NowPlaying, ViewTabs

S, SETTINGS_WARNINGS = load_settings()
P = S.colors
SEEK = S.playback.seek_seconds
VOLUME_STEP = S.playback.volume_step

THEME = Theme(
    name="pld",
    primary=P.border,  # bordi non attivi
    secondary=P.border,
    accent=P.border_focus,  # bordo attivo
    foreground=P.text,
    background=P.background,
    surface=P.background,
    panel=P.background,
    dark=Color.parse(P.background).brightness < 0.5,
)


# nome in config.toml [keys] -> (azione della TUI, descrizione)
ACTIONS = {
    "play_pause": ("play_pause", "Pausa"),
    "next": ("skip_next", "Avanti"),
    "prev": ("skip_prev", "Indietro"),
    "seek_back": (f"seek(-{SEEK})", f"−{SEEK}s"),
    "seek_forward": (f"seek({SEEK})", f"+{SEEK}s"),
    "volume_up": (f"volume({VOLUME_STEP})", "Vol+"),
    "volume_down": (f"volume(-{VOLUME_STEP})", "Vol−"),
    "cycle_view": ("toggle_view", "Cambia vista"),
    "search": ("focus_search", "Cerca"),
    "online": ("go_online", "Cerca online"),
    "add": ("add", "Aggiungi"),
    "add_next": ("add_next", "Suona dopo"),
    "remove": ("remove_selected", "Rimuovi"),
    "clear_queue": ("clear_queue", "Svuota coda"),
    "focus_library": ("focus_pane('library')", "Libreria"),
    "focus_queue": ("focus_pane('queue')", "Coda"),
    "down": ("move(1)", "Giù"),
    "up": ("move(-1)", "Su"),
    "top": ("jump('top')", "Inizio"),
    "bottom": ("jump('bottom')", "Fine"),
    "help": ("toggle_help", "Comandi"),
    "quit": ("quit", "Esci"),
}

# mentre scrivi nella ricerca si disattivano le azioni con tasti "da testo" (lettere, spazio, frecce...)
INPUT_BLOCKED = {action for name, (action, _) in ACTIONS.items() if types_text(S.keys[name])}


class PldApp(App):
    ENABLE_COMMAND_PALETTE = False

    CSS = """
    Screen { background: $pld-bg; color: $pld-text; }
    #panes { height: 1fr; }
    #tabs { height: 1; width: 100%; padding: 0 1; }
    #library > Tree, #library > DataTable { width: 1fr; height: 1fr; }
    #bottom { height: 4; }
    NowPlaying { width: 1fr; height: 4; }
    HelpPane {
        dock: right;
        width: 46;
        height: 100%;
        padding: 0 1;
        display: none;
        background: $pld-bg;
        color: $pld-text;
        border: round $primary;
    }

    Input, DataTable, Tree, NowPlaying {
        background: $pld-bg;
        color: $pld-text;
        border: round $primary;
    }
    Input:focus, DataTable:focus, Tree:focus { border: round $accent; }
    Input > .input--placeholder { color: $pld-muted; }

    DataTable > .datatable--header {
        background: $pld-bg;
        color: $pld-text-bright;
        text-style: bold;
    }
    DataTable > .datatable--cursor,
    DataTable:focus > .datatable--cursor {
        background: $pld-selection;
        color: $pld-highlight;
    }
    Tree > .tree--cursor,
    Tree:focus > .tree--cursor {
        background: $pld-selection;
        color: $pld-highlight;
    }
    """

    # I tasti vengono da config.toml ([keys]). Sono tutti "prioritari": valgono anche quando
    # un widget (per esempio l'albero con Spazio) li userebbe. Nel campo di ricerca i tasti
    # da testo si disattivano (vedi check_action). Esc torna sempre alla libreria.
    BINDINGS = [
        Binding(S.keys[name], action, label, priority=True)
        for name, (action, label) in ACTIONS.items()
    ] + [Binding("escape", "back_to_library", show=False)]

    def get_css_variables(self) -> dict[str, str]:
        variables = super().get_css_variables()
        variables.update(
            {
                "pld-bg": P.background,
                "pld-text": P.text,
                "pld-text-bright": P.text_bright,
                "pld-highlight": P.highlight,
                "pld-muted": P.muted,
                "pld-selection": P.selection,
            }
        )
        return variables

    def __init__(self) -> None:
        super().__init__()
        warnings = list(SETTINGS_WARNINGS)

        # le viste attive vengono da config.toml (views.enabled)
        self.view_names = [n for n in S.views if n in AVAILABLE]
        for n in S.views:
            if n not in AVAILABLE:
                warnings.append(
                    f"views.enabled: vista sconosciuta '{n}' (disponibili: {', '.join(AVAILABLE)})"
                )
        if not self.view_names:
            warnings.append("views.enabled: nessuna vista valida, uso quelle predefinite")
            self.view_names = list(AVAILABLE)

        # notifiche desktop: servono notify-send (libnotify) e, in config, enabled = true
        notify_on = S.notifications.enabled
        if notify_on and shutil.which("notify-send") is None:
            warnings.append("Notifiche disattivate: notify-send non trovato (sudo dnf install libnotify)")
            notify_on = False
        self.notifier = Notifier(notify_on, S.notifications.cover, S.notifications.timeout_seconds)
        self._notified: tuple | None = None  # (posizione, percorso) dell'ultimo brano notificato
        self.startup_warnings = warnings

        self.view = self.view_names[0]
        self.library_views: dict = {}  # nome -> widget, riempito in on_mount
        self.query_text = ""
        self.local_count = 0  # quanti risultati locali ha la vista attuale
        self.queue: list[Track] = []  # specchio della playlist di mpv
        self.player = Player(on_change=self.player_changed)
        self._shown_index: int | None = None
        self._search_timer: Timer | None = None

        cfg = config.load()
        self.music_dir = Path(cfg["music_dir"]) if "music_dir" in cfg else None
        self.download_status = ""
        self._dl_lock = threading.Lock()  # un download alla volta

    def compose(self) -> ComposeResult:
        yield Input(
            placeholder=(
                f"Cerca artista, album o titolo  ( {display_key(S.keys['search'])} )"
                f"   ·   {display_key(S.keys['help'], first_only=True)} comandi"
            ),
            id="search",
        )
        yield ViewTabs({n: AVAILABLE[n].LABEL for n in self.view_names}, id="tabs")
        with Horizontal(id="panes"):
            with Vertical(id="library"):
                for name in self.view_names:
                    yield AVAILABLE[name](id=f"view-{name}")
            yield DataTable(id="queue", cursor_type="row")
        with Horizontal(id="bottom"):
            yield NowPlaying(id="now")
        yield HelpPane(id="help")

    async def on_mount(self) -> None:
        self.register_theme(THEME)
        self.theme = "pld"
        if self.startup_warnings:
            self.notify(escape("; ".join(self.startup_warnings)), severity="warning", timeout=10)

        self.library_views = {n: self.query_one(f"#view-{n}") for n in self.view_names}
        self.query_one("#library").styles.width = f"{100 - S.queue_width}fr"
        self.query_one("#queue").styles.width = f"{S.queue_width}fr"
        self.query_one("#queue", DataTable).add_columns("", "Titolo", "Artista")
        self.query_one(NowPlaying).border_title = "In riproduzione"
        self.render_queue()
        self.apply_view()

        await self.player.start()
        self.set_interval(0.1, self.refresh_now_playing)

    # --- viste ---
    def library_widget(self):
        return self.library_views[self.view]

    def apply_view(self) -> None:
        self.query_one(ViewTabs).show(self.view, self.download_status)
        for name, widget in self.library_views.items():
            widget.display = name == self.view
        self.refresh_view()
        self.library_widget().focus()

    def refresh_view(self) -> None:
        view = self.library_widget()
        if view.LOCAL:
            view.load(self.query_text)
            self.local_count = view.total

    # --- coda e riproduzione ---
    def render_queue(self) -> None:
        table = self.query_one("#queue", DataTable)
        row = table.cursor_row
        table.clear()
        for i, t in enumerate(self.queue):
            mark = "▶" if i == self.player.index else ""
            table.add_row(Text(mark), Text(t.title), Text(t.artist))
        if self.queue:
            table.move_cursor(row=min(row, len(self.queue) - 1))
        table.border_title = f"Coda ({len(self.queue)})"

    async def enqueue(
        self, tracks: list[Track], play_next: bool = False, notify: bool = True
    ) -> None:
        playing = self.player.path is not None and self.player.index is not None
        if play_next and playing:
            at = self.player.index + 1
            for t in reversed(tracks):  # ognuna va "subito dopo l'attuale": all'indietro resta l'ordine giusto
                await self.player.play_next(t.path)
            self.queue[at:at] = tracks
            message = f"Subito dopo l'attuale: {len(tracks)}"
        else:  # niente in riproduzione: coincide con accodare, e parte
            for t in tracks:
                await self.player.enqueue(t.path)
                self.queue.append(t)
            message = f"Aggiunti alla coda: {len(tracks)}"
        self.render_queue()
        self.maybe_notify()
        if notify:
            self.notify(message)

    def player_changed(self) -> None:
        # chiamata da Player a ogni variazione (tranne time-pos)
        if self.player.index != self._shown_index:
            self._shown_index = self.player.index
            self.render_queue()
        self.refresh_now_playing()
        self.maybe_notify()

    def maybe_notify(self) -> None:
        """Una notifica per ogni brano che parte (anche con n, b, Invio sulla coda o fine brano)."""
        if not self.notifier.enabled:
            return
        index, path = self.player.index, self.player.path
        if path is None or index is None:
            self._notified = None  # fermo: se riparte lo stesso brano, si notifica di nuovo
            return
        if not (0 <= index < len(self.queue)):
            return
        track = self.queue[index]
        if Path(track.path) != Path(path):
            return  # gli eventi di mpv e la coda non sono ancora allineati: al prossimo giro
        if (index, path) == self._notified:
            return
        self._notified = (index, path)
        # exclusive: se salti più brani di fila, vale solo l'ultimo
        self.run_worker(self._show_notification(track), group="notify", exclusive=True)

    async def _show_notification(self, track: Track) -> None:
        error = await self.notifier.show(track.title, track.artist, track.album, track.path)
        if error:
            self.notify(escape(error), severity="warning", timeout=10)

    def refresh_now_playing(self) -> None:
        index = self.player.index
        playing = self.player.path is not None and index is not None
        track = self.queue[index] if playing and 0 <= index < len(self.queue) else None
        self.query_one(NowPlaying).show(self.player, track)

    async def run_player(self, coro) -> None:
        try:
            await coro
        except RuntimeError as e:
            self.notify(str(e), severity="warning")

    # --- ricerca online e download ---
    def go_online(self) -> None:
        if "online" not in self.library_views:
            self.notify(
                'La vista Online non è attiva: aggiungi "online" a views.enabled in config.toml',
                severity="warning",
            )
            return
        query = self.query_text.strip()
        if not query:
            self.notify("Scrivi cosa cercare (/), poi Invio", severity="warning")
            return
        if self.view != "online":
            self.view = "online"
            self.apply_view()
        self.online_search(query)
        self.library_widget().focus()

    @work(exclusive=True, group="online")
    async def online_search(self, query: str) -> None:
        view: OnlineView = self.library_views["online"]
        view.border_title = "Online — ricerca in corso…"
        try:
            albums, songs = await asyncio.to_thread(online.search, query)
        except Exception as e:
            view.border_title = "Online — errore"
            self.notify(
                f"Ricerca online non riuscita: {escape(str(e))[:100]}",
                severity="error",
            )
            return

        view.set_results([*albums, *songs])
        if not view.items:
            self.notify("Nessun risultato online")

    def set_status(self, text: str) -> None:
        self.download_status = text
        self.query_one(ViewTabs).show(self.view, text)

    @work(thread=True, group="download")
    def start_download(self, item) -> None:
        with self._dl_lock:  # gli altri aspettano il loro turno
            try:
                if isinstance(item, online.OnlineAlbum):
                    tracks = online.album_tracks(item.browse_id)
                else:
                    tracks = online.song_info(item)

                def progress(i: int, n: int, title: str) -> None:
                    self.call_from_thread(self.set_status, f"⇣ {i}/{n}  {title}")

                def ready(info: online.TrackInfo, path: Path) -> None:
                    # appena un brano è pronto lo metto in coda (e parte, se non suona niente)
                    track = Track(str(path), info.artists, info.album, info.number, info.title)
                    self.call_from_thread(self.enqueue, [track], notify=False)

                done, errors = downloader.download_tracks(
                    tracks, self.music_dir, progress, ready
                )
                if done:
                    self.call_from_thread(self.set_status, "⇣ aggiorno la libreria…")
                    scan(self.music_dir)
            except Exception as e:
                self.call_from_thread(self.set_status, "")
                self.call_from_thread(
                    self.notify,
                    f"Download non riuscito: {escape(str(e))[:120]}",
                    severity="error",
                )
                return

            self.call_from_thread(self.set_status, "")
            if errors:
                self.call_from_thread(
                    self.notify,
                    f"Scaricati {done}/{len(tracks)}. Primo errore: {escape(errors[0])[:120]}",
                    severity="warning",
                    timeout=10,
                )
            else:
                msg = (
                    "Scaricato e accodato 1 brano"
                    if done == 1
                    else f"Scaricati e accodati {done} brani"
                )
                self.call_from_thread(self.notify, msg)

    # --- eventi ---
    @on(Input.Changed, "#search")
    def search_changed(self, event: Input.Changed) -> None:
        self.query_text = event.value
        if not self.library_widget().LOCAL:
            return  # la rete si interroga solo con Invio
        # aspetto che smetti di digitare prima di rifare la ricerca
        if self._search_timer is not None:
            self._search_timer.stop()
        self._search_timer = self.set_timer(0.15, self.refresh_view)

    @on(Input.Submitted, "#search")
    def search_submitted(self) -> None:
        if self._search_timer is not None:
            self._search_timer.stop()
        if self.view == "online":
            self.go_online()
            return
        self.refresh_view()  # nel caso il ritardo non fosse ancora scaduto
        if self.local_count == 0 and self.query_text.strip() and "online" in self.library_views:
            self.go_online()  # niente in locale: cerco in rete
        else:
            self.library_widget().focus()

    @on(DataTable.RowSelected, "SongsView")
    async def song_selected(self, event: DataTable.RowSelected) -> None:
        await self.enqueue([event.data_table.tracks[event.cursor_row]])

    @on(DataTable.RowSelected, "#queue")
    async def queue_selected(self, event: DataTable.RowSelected) -> None:
        await self.run_player(self.player.play_index(event.cursor_row))

    @on(DataTable.RowSelected, "OnlineView")
    def online_selected(self, event: DataTable.RowSelected) -> None:
        if self.music_dir is None:
            self.notify("Imposta prima la cartella con: pld config", severity="error")
            return
        item = event.data_table.items[event.cursor_row]
        if self._dl_lock.locked():
            self.notify("In coda: parte dopo il download in corso")
        else:
            self.notify("Download avviato")
        self.start_download(item)

    @on(Tree.NodeSelected)
    async def node_selected(self, event: Tree.NodeSelected) -> None:
        # su album e artisti Invio espande/chiude da solo; sui brani li accodiamo
        if isinstance(event.node.data, Track):
            await self.enqueue([event.node.data])

    # --- azioni (le scorciatoie) ---
    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        # mentre scrivi nella ricerca, i tasti che servono anche al testo restano al campo
        if isinstance(self.focused, Input):
            full = f"{action}({', '.join(map(repr, parameters))})" if parameters else action
            if full in INPUT_BLOCKED:
                return False
        return True

    async def action_quit(self) -> None:
        await self.player.close()
        self.exit()

    def action_focus_search(self) -> None:
        self.query_one("#search", Input).focus()

    def action_toggle_view(self) -> None:
        names = self.view_names
        self.view = names[(names.index(self.view) + 1) % len(names)]
        self.apply_view()

    def action_go_online(self) -> None:
        self.go_online()

    def action_toggle_help(self) -> None:
        pane = self.query_one(HelpPane)
        pane.display = not pane.display

    def action_back_to_library(self) -> None:
        self.library_widget().focus()

    def action_focus_pane(self, pane: str) -> None:
        widget = self.library_widget() if pane == "library" else self.query_one("#queue")
        widget.focus()

    def action_move(self, delta: int) -> None:
        widget = self.focused
        if isinstance(widget, (DataTable, Tree)):
            if delta > 0:
                widget.action_cursor_down()
            else:
                widget.action_cursor_up()

    def action_jump(self, where: str) -> None:
        widget = self.focused
        if isinstance(widget, DataTable) and widget.row_count:
            widget.move_cursor(row=0 if where == "top" else widget.row_count - 1)
        elif isinstance(widget, Tree):
            widget.cursor_line = 0 if where == "top" else widget.last_line

    def selected_tracks(self) -> list[Track]:
        """I brani sotto il cursore della vista attiva (se ha il focus)."""
        view = self.library_widget()
        return view.selected_tracks() if self.focused is view else []

    async def action_add(self) -> None:
        tracks = self.selected_tracks()
        if tracks:
            await self.enqueue(tracks)

    async def action_add_next(self) -> None:
        tracks = self.selected_tracks()
        if tracks:
            await self.enqueue(tracks, play_next=True)

    async def action_remove_selected(self) -> None:
        queue = self.query_one("#queue", DataTable)
        if self.focused is not queue or not self.queue:
            return
        row = queue.cursor_row
        try:
            await self.player.remove(row)
        except RuntimeError as e:
            self.notify(str(e), severity="warning")
            return
        del self.queue[row]
        self.render_queue()

    async def action_clear_queue(self) -> None:
        try:
            await self.player.clear()
        except RuntimeError as e:
            self.notify(escape(str(e)), severity="warning")
            return
        self.queue.clear()
        self.render_queue()
        self.notify("Coda svuotata")

    async def action_play_pause(self) -> None:
        await self.run_player(self.player.toggle_pause())

    async def action_skip_next(self) -> None:
        await self.run_player(self.player.next())

    async def action_skip_prev(self) -> None:
        await self.run_player(self.player.prev())

    async def action_seek(self, seconds: int) -> None:
        await self.run_player(self.player.seek(seconds))

    async def action_volume(self, delta: int) -> None:
        await self.run_player(self.player.add_volume(delta))
