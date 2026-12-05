"""Interface widgets: the now-playing bar, the view tabs and the commands panel."""

from rich.text import Text
from textual.widgets import Static

from .keys import display_key
from .library import Track
from .player import Player
from .settings import load_settings
from .text import fmt_time

_SETTINGS = load_settings()[0]
P = _SETTINGS.colors
_SEEK = _SETTINGS.playback.seek_seconds
_STEP = _SETTINGS.playback.volume_step
_KEYS = _SETTINGS.keys


def _keys(*actions: str) -> str:
    """The keys of one or more actions as shown in the panel: 'n  b'."""
    return "  ".join(display_key(_KEYS[name]) for name in actions)


HELP = [
    ("Playback", [
        (_keys("play_pause"), "Pause / resume"),
        (_keys("next", "prev"), "Next / previous"),
        (_keys("seek_back", "seek_forward"), f"−{_SEEK} s / +{_SEEK} s"),
        (_keys("volume_up", "volume_down"), f"Volume ±{_STEP}"),
        (_keys("shuffle"), "Shuffle the rest of the queue"),
        (_keys("repeat"), "Repeat: off / queue / song"),
    ]),
    ("Library", [
        (_keys("cycle_view"), "Switch view"),
        (_keys("search"), "Search (Enter or Esc to leave)"),
        (_keys("online"), "Search online for the typed text"),
        ("Enter", "Open album/artist, queue song"),
        (_keys("add"), "Add to queue"),
        (_keys("add_next"), "Play after the current song"),
        (_keys("add_to_playlist"), "Add to a playlist"),
    ]),
    ("Queue", [
        ("Enter", "Play this song"),
        (_keys("remove"), "Remove from the queue"),
        (_keys("clear_queue"), "Clear the queue and stop"),
    ]),
    ("Playlists", [
        (_keys("remove"), "Remove song / delete playlist"),
        (_keys("playlist_move_down", "playlist_move_up"), "Move song down / up"),
    ]),
    ("Online", [
        ("Enter", "Download song or album"),
    ]),
    ("Navigation", [
        (_keys("down", "up"), "Down / up"),
        (_keys("top", "bottom"), "Top / bottom"),
        (_keys("focus_library", "focus_queue"), "Library / queue"),
    ]),
    ("Other", [
        (_keys("help"), "Show / hide commands"),
        (_keys("quit"), "Quit"),
    ]),
]


class NowPlaying(Static):
    """Bottom bar: title, artist, time, progress and volume."""

    _last_key: tuple | None = None

    def show(self, player: Player, track: Track | None) -> None:
        width = self.size.width
        if width <= 0:
            return

        if track is None:
            key = ("idle", width)
            if key != self._last_key:
                self._last_key = key
                self.update(Text("Nothing playing", style=P.muted))
            return

        vol = f"vol {int(player.volume)}%"
        if player.repeat != "off":
            vol += f"  repeat {player.repeat}"
        left, right = fmt_time(player.position), fmt_time(player.duration)
        bar_width = max(width - len(left) - len(right) - len(vol) - 4, 5)
        ratio = min(max(player.position / player.duration, 0), 1) if player.duration else 0
        filled = int(bar_width * ratio)

        key = (track.path, player.paused, vol, left, right, filled, width)
        if key == self._last_key:
            return  # nothing visible changed: do not redraw
        self._last_key = key

        icon = "‖" if player.paused else "▶"
        head = Text()
        head.append(f"{icon} {track.title}", style=f"bold {P.text_bright}")
        head.append(f"  —  {track.artist}", style=P.text)
        head.truncate(width, overflow="ellipsis")

        bar = Text()
        bar.append(f"{left} ", style=P.text)
        bar.append("━" * filled, style=P.bar_fill)
        bar.append("─" * (bar_width - filled), style=P.bar_empty)
        bar.append(f" {right}  {vol}", style=P.text)

        self.update(Text("\n").join([head, bar]))


class ViewTabs(Static):
    """Row with the names of the active views: the current one is highlighted."""

    def __init__(self, labels: dict[str, str], **kwargs) -> None:
        super().__init__(**kwargs)
        self.tab_labels = labels  # view name -> label

    def show(self, current: str, status: str = "") -> None:
        text = Text()
        for key, name in self.tab_labels.items():
            if text:
                text.append("   ")
            if key == current:
                text.append(f" {name} ", style=f"bold {P.highlight} on {P.selection}")
            else:
                text.append(f" {name} ", style=P.text_dim)
        if status:
            text.append(f"     {status}", style=P.text)
        if self.size.width > 0:
            text.truncate(self.size.width, overflow="ellipsis")
        self.update(text)


class HelpPane(Static):
    """Side panel with the commands, hidden until you press ?."""

    def on_mount(self) -> None:
        self.border_title = "Commands"
        text = Text()
        key_width = max(len(k) for _, rows in HELP for k, _ in rows) + 2
        for i, (section, rows) in enumerate(HELP):
            if i:
                text.append("\n")
            text.append(f"{section}\n", style=f"bold {P.text_bright}")
            for keys, description in rows:
                text.append(f"{keys:<{key_width}}", style=f"bold {P.highlight}")
                text.append(f"{description}\n", style=P.text)
        self.update(text)
