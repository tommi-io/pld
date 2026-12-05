import asyncio
import threading
from pathlib import Path

from rich.markup import escape
from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.color import Color
from textual.containers import Horizontal, Vertical
from textual.screen import ModalScreen
from textual.theme import Theme
from textual.timer import Timer
from textual.widgets import DataTable, Input, Tree

from . import config, downloader, online, playlists, session
from .keys import display_key, types_text
from .library import Track
from .mpris import Mpris
from .notify import Notifier, available as notifications_available
from .player import Player
from .playlists import PlaylistEntry, PlaylistRef
from .scanner import scan
from .screens import ConfirmScreen, PlaylistPicker
from .session import REPEAT_MODES, Session
from .settings import load_settings
from .shuffle import moves_for, shuffle_order
from .views import AVAILABLE, OnlineView, PlaylistsView
from .widgets import HelpPane, NowPlaying, ViewTabs

S, SETTINGS_WARNINGS = load_settings()
P = S.colors
SEEK = S.playback.seek_seconds
VOLUME_STEP = S.playback.volume_step

THEME = Theme(
    name="pld",
    primary=P.border,  # inactive borders
    secondary=P.border,
    accent=P.border_focus,  # active border
    foreground=P.text,
    background=P.background,
    surface=P.background,
    panel=P.background,
    dark=Color.parse(P.background).brightness < 0.5,
)


# name in config.toml [keys] -> (TUI action, description)
ACTIONS = {
    "play_pause": ("play_pause", "Pause"),
    "next": ("skip_next", "Next"),
    "prev": ("skip_prev", "Previous"),
    "seek_back": (f"seek(-{SEEK})", f"−{SEEK}s"),
    "seek_forward": (f"seek({SEEK})", f"+{SEEK}s"),
    "volume_up": (f"volume({VOLUME_STEP})", "Vol+"),
    "volume_down": (f"volume(-{VOLUME_STEP})", "Vol−"),
    "shuffle": ("shuffle", "Shuffle"),
    "repeat": ("cycle_repeat", "Repeat"),
    "cycle_view": ("toggle_view", "Switch view"),
    "search": ("focus_search", "Search"),
    "online": ("go_online", "Search online"),
    "add": ("add", "Add"),
    "add_next": ("add_next", "Play next"),
    "add_to_playlist": ("add_to_playlist", "Add to playlist"),
    "remove": ("remove_selected", "Remove"),
    "clear_queue": ("clear_queue", "Clear queue"),
    "playlist_move_up": ("playlist_move(-1)", "Move up"),
    "playlist_move_down": ("playlist_move(1)", "Move down"),
    "focus_library": ("focus_pane('library')", "Library"),
    "focus_queue": ("focus_pane('queue')", "Queue"),
    "down": ("move(1)", "Down"),
    "up": ("move(-1)", "Up"),
    "top": ("jump('top')", "Top"),
    "bottom": ("jump('bottom')", "Bottom"),
    "help": ("toggle_help", "Commands"),
    "quit": ("quit", "Quit"),
}

# while typing in the search box, actions with "text" keys (letters, space, arrows...) are disabled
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

    PlaylistPicker, ConfirmScreen { align: center middle; }
    #picker, #confirm {
        width: 52;
        height: auto;
        max-height: 24;
        padding: 0 1;
        background: $pld-bg;
        border: round $accent;
    }
    #picker-title { color: $pld-text-bright; text-style: bold; }
    #picker-list { height: auto; max-height: 14; border: none; background: $pld-bg; }
    #confirm-hint { color: $pld-muted; }
    OptionList > .option-list--option-highlighted {
        background: $pld-selection;
        color: $pld-highlight;
    }
    """

    # The keys come from config.toml ([keys]). They are all "priority" bindings: they win even
    # when a widget (for example the tree with Space) would use them. In the search box the
    # text keys are disabled (see check_action). Esc always goes back to the library.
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

    def __init__(self, mpv_command: list[str] | None = None) -> None:
        super().__init__()
        warnings = list(SETTINGS_WARNINGS)

        # the active views come from config.toml (views.enabled)
        self.view_names = [n for n in S.views if n in AVAILABLE]
        for n in S.views:
            if n not in AVAILABLE:
                warnings.append(
                    f"views.enabled: unknown view '{n}' (available: {', '.join(AVAILABLE)})"
                )
        if not self.view_names:
            warnings.append("views.enabled: no valid view, using the defaults")
            self.view_names = list(AVAILABLE)

        # desktop notifications: enabled in the config, and the platform's tool must be there
        notify_on = S.notifications.enabled
        if notify_on:
            usable, hint = notifications_available()
            if not usable:
                warnings.append(f"Notifications disabled: {hint}")
                notify_on = False
        self.notifier = Notifier(notify_on, S.notifications.cover, S.notifications.timeout_seconds)
        self._notified: tuple | None = None  # (position, path) of the last song notified
        self.startup_warnings = warnings

        self.view = self.view_names[0]
        self.library_views: dict = {}  # name -> widget, filled in on_mount
        self.query_text = ""
        self.local_count = 0  # how many local results the current view has
        self.queue: list[Track] = []  # mirror of mpv's playlist
        self.player = Player(on_change=self.player_changed, mpv_command=mpv_command)
        # False until mpv is up and the last session is back: saving before that would
        # overwrite the saved queue with an empty one (for example when mpv fails to start)
        self._session_ready = False
        self.mpris = Mpris(self)
        self.player.on_seeked = self.mpris.seeked
        self._shown_index: int | None = None
        self._search_timer: Timer | None = None

        cfg = config.load()
        self.music_dir = Path(cfg["music_dir"]) if "music_dir" in cfg else None
        self.download_status = ""
        self._dl_lock = threading.Lock()  # one download at a time

    def compose(self) -> ComposeResult:
        yield Input(
            placeholder=(
                f"Search artist, album or title  ( {display_key(S.keys['search'])} )"
                f"   ·   {display_key(S.keys['help'], first_only=True)} commands"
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
        self.query_one("#queue", DataTable).add_columns("", "Title", "Artist")
        self.query_one(NowPlaying).border_title = "Now playing"
        self.render_queue()
        self.apply_view()

        try:
            await self.player.start()
        except RuntimeError as e:  # mpv missing or not starting: say so instead of a traceback
            await self.player.close()  # stops an mpv that started but never answered
            self.exit(return_code=1, message=str(e))
            return
        if S.playback.resume:
            await self.restore_session()
        self._session_ready = True
        self.render_queue()
        if S.playback.media_keys:
            problem = await self.mpris.start()
            if problem:
                self.notify(escape(problem), severity="warning", timeout=10)
        self.set_interval(0.1, self.refresh_now_playing)

    async def restore_session(self) -> None:
        saved = session.load()
        if saved is None:
            return
        saved = session.prune(saved)
        if saved.index is not None:
            # the restored song is paused, not starting: no desktop notification for it
            self._notified = (saved.index, saved.tracks[saved.index].path)
        try:
            await self.player.restore(
                [t.path for t in saved.tracks], saved.index, saved.position, saved.volume
            )
            await self.player.set_repeat(saved.repeat)
        except RuntimeError as e:
            # half a queue in mpv and none (or all) in our copy would not match: start empty
            self.notify(escape(f"Could not restore the last queue: {e}"), severity="warning")
            await self.run_player(self.player.clear())
            return
        self.queue = list(saved.tracks)

    def save_session(self) -> None:
        if not (S.playback.resume and self._session_ready):
            return
        index = self.player.index
        current = self.player.path is not None and index is not None and 0 <= index < len(self.queue)
        session.save(
            Session(
                list(self.queue),
                index if current else None,
                self.player.position if current else 0.0,
                self.player.repeat,
                self.player.volume,
            )
        )

    # --- views ---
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

    def library_changed(self) -> None:
        """After a scan: views that skip reloading the same search must reload next time."""
        for view in self.library_views.values():
            if hasattr(view, "forget"):
                view.forget()

    # --- queue and playback ---
    def render_queue(self) -> None:
        table = next(self.query("#queue").results(DataTable), None)
        if table is None:
            return  # the app is shutting down: mpv events can still arrive
        row = table.cursor_row
        table.clear()
        for i, t in enumerate(self.queue):
            mark = "▶" if i == self.player.index else ""
            table.add_row(Text(mark), Text(t.title), Text(t.artist))
        if self.queue:
            table.move_cursor(row=min(row, len(self.queue) - 1))
        table.border_title = f"Queue ({len(self.queue)})"
        self.save_session()  # every queue change and every song change ends up here
        self.mpris.update()

    async def enqueue(
        self, tracks: list[Track], play_next: bool = False, notify: bool = True
    ) -> None:
        playing = self.player.path is not None and self.player.index is not None
        if play_next and playing:
            at = self.player.index + 1
            for t in reversed(tracks):  # each one goes "right after the current one": going backwards keeps the right order
                await self.player.play_next(t.path)
            self.queue[at:at] = tracks
            message = f"Playing next: {len(tracks)}"
        else:  # nothing playing: same as adding to the queue, and it starts
            for t in tracks:
                await self.player.enqueue(t.path)
                self.queue.append(t)
            message = f"Added to queue: {len(tracks)}"
        self.render_queue()
        self.maybe_notify()
        if notify:
            self.notify(message)

    def player_changed(self) -> None:
        # called by Player on every change (except time-pos)
        if self.player.index != self._shown_index:
            self._shown_index = self.player.index
            self.render_queue()
        self.refresh_now_playing()
        self.maybe_notify()
        self.mpris.update()

    def maybe_notify(self) -> None:
        """One notification for every song that starts (also with next, previous, Enter on the queue, or when a song ends)."""
        if not self.notifier.enabled:
            return
        index, path = self.player.index, self.player.path
        if path is None or index is None:
            self._notified = None  # stopped: if the same song starts again, notify again
            return
        if not (0 <= index < len(self.queue)):
            return
        track = self.queue[index]
        if Path(track.path) != Path(path):
            return  # mpv's events and the queue are not aligned yet: try again next time
        if (index, path) == self._notified:
            return
        self._notified = (index, path)
        # exclusive: if you skip several songs in a row, only the last one counts
        self.run_worker(self._show_notification(track), group="notify", exclusive=True)

    async def _show_notification(self, track: Track) -> None:
        error = await self.notifier.show(track.title, track.artist, track.album, track.path)
        if error:
            self.notify(escape(error), severity="warning", timeout=10)

    def refresh_now_playing(self) -> None:
        index = self.player.index
        playing = self.player.path is not None and index is not None
        track = self.queue[index] if playing and 0 <= index < len(self.queue) else None
        # query, not query_one: while the app shuts down the timer can fire after the bar is gone
        for bar in self.query(NowPlaying):
            bar.show(self.player, track)

    async def run_player(self, coro) -> None:
        try:
            await coro
        except RuntimeError as e:
            self.notify(str(e), severity="warning")

    # --- online search and downloads ---
    def go_online(self) -> None:
        if "online" not in self.library_views:
            self.notify(
                'The Online view is disabled: add "online" to views.enabled in config.toml',
                severity="warning",
            )
            return
        query = self.query_text.strip()
        if not query:
            self.notify("Type what to search for (/), then press Enter", severity="warning")
            return
        if self.view != "online":
            self.view = "online"
            self.apply_view()
        self.online_search(query)
        self.library_widget().focus()

    @work(exclusive=True, group="online")
    async def online_search(self, query: str) -> None:
        view: OnlineView = self.library_views["online"]
        view.border_title = "Online — searching…"
        try:
            albums, songs = await asyncio.to_thread(online.search, query)
        except Exception as e:
            view.border_title = "Online — error"
            self.notify(
                f"Online search failed: {escape(str(e))[:100]}",
                severity="error",
            )
            return

        view.set_results([*albums, *songs])
        if not view.items:
            self.notify("No online results")

    def set_status(self, text: str) -> None:
        self.download_status = text
        self.query_one(ViewTabs).show(self.view, text)

    @work(thread=True, group="download")
    def start_download(self, item) -> None:
        with self._dl_lock:  # the others wait for their turn
            try:
                if isinstance(item, online.OnlineAlbum):
                    tracks = online.album_tracks(item.browse_id)
                else:
                    tracks = online.song_info(item)

                def progress(i: int, n: int, title: str) -> None:
                    self.call_from_thread(self.set_status, f"⇣ {i}/{n}  {title}")

                def ready(info: online.TrackInfo, path: Path) -> None:
                    # queue each song as soon as it is ready (it starts if nothing is playing)
                    track = Track(str(path), info.artists, info.album, info.number, info.title)
                    self.call_from_thread(self.enqueue, [track], notify=False)

                done, errors = downloader.download_tracks(
                    tracks, self.music_dir, progress, ready
                )
                if done:
                    self.call_from_thread(self.set_status, "⇣ updating library…")
                    scan(self.music_dir)
                    self.call_from_thread(self.library_changed)
            except Exception as e:
                self.call_from_thread(self.set_status, "")
                self.call_from_thread(
                    self.notify,
                    f"Download failed: {escape(str(e))[:120]}",
                    severity="error",
                )
                return

            self.call_from_thread(self.set_status, "")
            if errors:
                self.call_from_thread(
                    self.notify,
                    f"Downloaded {done}/{len(tracks)}. First error: {escape(errors[0])[:120]}",
                    severity="warning",
                    timeout=10,
                )
            else:
                msg = (
                    "Downloaded and queued 1 song"
                    if done == 1
                    else f"Downloaded and queued {done} songs"
                )
                self.call_from_thread(self.notify, msg)

    # --- events ---
    @on(Input.Changed, "#search")
    def search_changed(self, event: Input.Changed) -> None:
        self.query_text = event.value
        if not self.library_widget().LOCAL:
            return  # the network is only queried on Enter
        # wait until you stop typing before searching again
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
        self.refresh_view()  # in case the delay had not expired yet
        if (
            self.local_count == 0
            and self.query_text.strip()
            and "online" in self.library_views
            and getattr(self.library_widget(), "ONLINE_FALLBACK", True)
        ):
            self.go_online()  # nothing locally: search online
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
            self.notify("Set the music folder first with: pld config", severity="error")
            return
        item = event.data_table.items[event.cursor_row]
        if self._dl_lock.locked():
            self.notify("Queued: starts after the current download")
        else:
            self.notify("Download started")
        self.start_download(item)

    @on(Tree.NodeSelected)
    async def node_selected(self, event: Tree.NodeSelected) -> None:
        # on albums, artists and playlists Enter expands/collapses by itself; songs are queued
        data = event.node.data
        if isinstance(data, PlaylistEntry):
            if Path(data.track.path).exists():
                await self.enqueue([data.track])
            else:
                self.notify("The file is missing", severity="warning")
        elif isinstance(data, Track):
            await self.enqueue([data])

    # --- actions (the shortcuts) ---
    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        # a dialog (playlist picker, confirmation) owns the keyboard
        if self.screen_stack and isinstance(self.screen_stack[-1], ModalScreen):
            return False
        # while typing in the search box, keys that also type text stay with the field
        if isinstance(self.focused, Input):
            full = f"{action}({', '.join(map(repr, parameters))})" if parameters else action
            if full in INPUT_BLOCKED:
                return False
        return True

    async def action_quit(self) -> None:
        self.exit()  # on_unmount stops mpv

    async def on_unmount(self) -> None:
        # runs however the app ends (quit key, exit(), an error): save the queue while mpv
        # still knows the position, then stop mpv and remove its socket
        self.save_session()
        await self.mpris.close()
        await self.player.close()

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
            if where == "bottom" and hasattr(widget, "load_more"):
                widget.load_more(everything=True)  # the true end, not just the rows added so far
            widget.move_cursor(row=0 if where == "top" else widget.row_count - 1)
        elif isinstance(widget, Tree):
            widget.cursor_line = 0 if where == "top" else widget.last_line

    def selected_tracks(self) -> list[Track]:
        """The songs under the cursor of the active view (if it has the focus)."""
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
        if isinstance(self.focused, PlaylistsView):
            self.remove_from_playlists(self.focused)
            return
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

    # --- playlists ---
    def tracks_for_playlist(self) -> list[Track]:
        """What "add to a playlist" applies to: the queue row, the library selection or the song playing."""
        queue = self.query_one("#queue", DataTable)
        if self.focused is queue and self.queue:
            return [self.queue[queue.cursor_row]]
        tracks = self.selected_tracks()
        if tracks:
            return tracks
        index = self.player.index
        if self.player.path is not None and index is not None and 0 <= index < len(self.queue):
            return [self.queue[index]]
        return []

    def action_add_to_playlist(self) -> None:
        if self.music_dir is None:
            self.notify("Set the music folder first with: pld config", severity="error")
            return
        tracks = self.tracks_for_playlist()
        if not tracks:
            self.notify("Nothing selected to add", severity="warning")
            return
        names = playlists.list_playlists(playlists.playlist_dir())
        last = config.load().get("last_playlist")
        self.push_screen(
            PlaylistPicker(names, last),
            lambda name: self.finish_add_to_playlist(name, tracks),
        )

    def finish_add_to_playlist(self, name: str | None, tracks: list[Track]) -> None:
        if not name:  # the picker was cancelled
            return
        try:
            added, skipped, final = playlists.add_tracks(
                playlists.playlist_dir(), name, tracks, self.music_dir, S.playlists.allow_duplicates
            )
        except OSError as e:
            self.notify(escape(f"Could not update the playlist: {e}"), severity="error")
            return
        cfg = config.load()
        cfg["last_playlist"] = final  # the picker lists it first next time
        config.save(cfg)
        message = f"Added {added} to '{final}'"
        if skipped:
            message += f" ({skipped} already there)"
        self.notify(escape(message))
        if isinstance(self.library_widget(), PlaylistsView):
            self.refresh_view()

    def remove_from_playlists(self, view: PlaylistsView) -> None:
        """d in the Playlists view: removes a song, or deletes a whole playlist (after asking)."""
        node = view.cursor_node
        data = node.data if node is not None else None
        directory = playlists.playlist_dir()
        if isinstance(data, PlaylistEntry):
            try:
                playlists.remove_entry(directory, data.name, data.index, data.track.path, self.music_dir)
            except (OSError, ValueError) as e:
                self.notify(escape(str(e)), severity="warning")
                view.reload_playlist(node.parent)
                return
            view.reload_playlist(node.parent, select_index=data.index)
        elif isinstance(data, PlaylistRef):

            def confirmed(yes: bool | None) -> None:
                if not yes:
                    return
                try:
                    playlists.delete_playlist(directory, data.name)
                except OSError as e:
                    self.notify(escape(str(e)), severity="error")
                    return
                self.refresh_view()
                self.notify(escape(f"Deleted playlist '{data.name}'"))

            self.push_screen(ConfirmScreen(f"Delete playlist '{data.name}'?"), confirmed)

    def action_playlist_move(self, delta: int) -> None:
        """Move the selected song up (-1) or down (1) inside its playlist."""
        view = self.focused
        if not isinstance(view, PlaylistsView):
            return
        node = view.cursor_node
        data = node.data if node is not None else None
        if not isinstance(data, PlaylistEntry):
            return
        try:
            new_index = playlists.move_entry(
                playlists.playlist_dir(), data.name, data.index, data.track.path, delta, self.music_dir
            )
        except (OSError, ValueError) as e:
            self.notify(escape(str(e)), severity="warning")
            view.reload_playlist(node.parent)
            return
        if new_index != data.index:
            view.reload_playlist(node.parent, select_index=new_index)

    async def action_clear_queue(self) -> None:
        try:
            await self.player.clear()
        except RuntimeError as e:
            self.notify(escape(str(e)), severity="warning")
            return
        self.queue.clear()
        self.render_queue()
        self.notify("Queue cleared")

    async def action_shuffle(self) -> None:
        # awaited, not a worker: the app handles one key at a time, so nothing else (a second
        # shuffle, "play next", remove...) can change the queue between two moves
        await self.shuffle_queue()

    async def shuffle_queue(self) -> None:
        index = self.player.index if self.player.path is not None else None
        order = shuffle_order(len(self.queue), index)
        moves = moves_for(order)
        if not moves:
            return
        for src, dst in moves:
            try:
                await self.player.move(src, dst)
            except RuntimeError as e:
                self.notify(escape(str(e)), severity="warning")
                break
            # the same move on our copy, right away: the queue always matches mpv's playlist
            self.queue.insert(dst, self.queue.pop(src))
        else:
            self.notify("Queue shuffled")
        self.render_queue()

    async def action_cycle_repeat(self) -> None:
        mode = REPEAT_MODES[(REPEAT_MODES.index(self.player.repeat) + 1) % len(REPEAT_MODES)]
        await self.action_set_repeat(mode)

    async def action_set_repeat(self, mode: str) -> None:
        if mode not in REPEAT_MODES:
            return
        try:
            await self.player.set_repeat(mode)
        except RuntimeError as e:
            self.notify(escape(str(e)), severity="warning")
            return
        labels = {"off": "off", "all": "whole queue", "one": "current song"}
        self.notify(f"Repeat: {labels[mode]}")
        self.save_session()
        self.mpris.update()

    # without a key: used by the media controls (MPRIS)
    async def action_pause(self) -> None:
        await self.run_player(self.player.set_pause(True))

    async def action_resume(self) -> None:
        await self.run_player(self.player.set_pause(False))

    async def action_seek_to(self, seconds: float) -> None:
        await self.run_player(self.player.seek_to(seconds))

    async def action_set_volume(self, volume: int) -> None:
        await self.run_player(self.player.set_volume(volume))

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
