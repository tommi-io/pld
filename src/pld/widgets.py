"""Widget dell'interfaccia: barra in riproduzione, schede delle viste, pannello comandi."""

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
    """Il testo dei tasti di una o più azioni, come nel config: 'n  b'."""
    return "  ".join(display_key(_KEYS[name]) for name in actions)


HELP = [
    ("Riproduzione", [
        (_keys("play_pause"), "Pausa / riprendi"),
        (_keys("next", "prev"), "Successivo / precedente"),
        (_keys("seek_back", "seek_forward"), f"−{_SEEK} s / +{_SEEK} s"),
        (_keys("volume_up", "volume_down"), f"Volume ±{_STEP}"),
    ]),
    ("Libreria", [
        (_keys("cycle_view"), "Cambia vista"),
        (_keys("search"), "Cerca (Invio o Esc per uscire)"),
        (_keys("online"), "Cerca online il testo scritto"),
        ("Invio", "Apri album/artista, accoda brano"),
        (_keys("add"), "Aggiungi alla coda"),
        (_keys("add_next"), "Suona dopo il brano attuale"),
    ]),
    ("Coda", [
        ("Invio", "Suona questo brano"),
        (_keys("remove"), "Rimuovi dalla coda"),
        (_keys("clear_queue"), "Svuota la coda e ferma"),
    ]),
    ("Online", [
        ("Invio", "Scarica brano o album"),
    ]),
    ("Spostarsi", [
        (_keys("down", "up"), "Giù / su"),
        (_keys("top", "bottom"), "Inizio / fine"),
        (_keys("focus_library", "focus_queue"), "Libreria / coda"),
    ]),
    ("Altro", [
        (_keys("help"), "Mostra / nascondi comandi"),
        (_keys("quit"), "Esci"),
    ]),
]


class NowPlaying(Static):
    """Barra in basso: titolo, artista, tempo, avanzamento, volume."""

    _last_key: tuple | None = None

    def show(self, player: Player, track: Track | None) -> None:
        width = self.size.width
        if width <= 0:
            return

        if track is None:
            key = ("idle", width)
            if key != self._last_key:
                self._last_key = key
                self.update(Text("Niente in riproduzione", style=P.muted))
            return

        vol = f"vol {int(player.volume)}%"
        left, right = fmt_time(player.position), fmt_time(player.duration)
        bar_width = max(width - len(left) - len(right) - len(vol) - 4, 5)
        ratio = min(max(player.position / player.duration, 0), 1) if player.duration else 0
        filled = int(bar_width * ratio)

        key = (track.path, player.paused, vol, left, right, filled, width)
        if key == self._last_key:
            return  # niente di visibile è cambiato: non ridisegno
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
    """Riga con i nomi delle viste attive: quella in uso è evidenziata."""

    def __init__(self, labels: dict[str, str], **kwargs) -> None:
        super().__init__(**kwargs)
        self.tab_labels = labels  # nome della vista -> etichetta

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
    """Pannello laterale con i comandi, nascosto finché non premi ?."""

    def on_mount(self) -> None:
        self.border_title = "Comandi"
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
