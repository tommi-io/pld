"""Configurazione di pld: ~/.config/pld/config.toml (modificabile a mano)."""

import functools
import os
import re
import tomllib
from pathlib import Path
from types import SimpleNamespace

from .keys import KEYS, find_conflicts

# nome: (valore predefinito, descrizione che finisce nel file)
COLORS = {
    "background": ("#000000", "sfondo di tutta l'app"),
    "text": ("#a0a0a0", "testo normale"),
    "text_bright": ("#d0d0d0", "titoli, intestazioni, brano in riproduzione"),
    "highlight": ("#ffffff", "scheda attiva, tasti nel pannello comandi, riga selezionata"),
    "text_dim": ("#6a6a6a", "nomi delle schede non attive"),
    "muted": ("#555555", "testo secondario (suggerimenti, 'niente in riproduzione')"),
    "border": ("#555555", "bordi dei pannelli"),
    "border_focus": ("#a0a0a0", "bordo del pannello attivo"),
    "selection": ("#2a2a2a", "sfondo della riga selezionata e della scheda attiva"),
    "bar_fill": ("#d0d0d0", "parte già riprodotta della barra di avanzamento"),
    "bar_empty": ("#444444", "parte ancora da riprodurre"),
}

DEFAULT_VIEWS = ["album", "artist", "all", "online"]
DEFAULT_QUEUE_WIDTH = 33
DEFAULT_SEEK_SECONDS = 10
DEFAULT_VOLUME_STEP = 5
DEFAULT_DOWNLOAD_FORMAT = "mp3"
DEFAULT_MP3_BITRATE = 256
DEFAULT_NOTIFY_TIMEOUT = 5
DOWNLOAD_FORMATS = ("mp3", "m4a", "opus")

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def config_dir() -> Path:
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "pld"


def settings_path() -> Path:
    return config_dir() / "config.toml"


def _is_hex(value) -> bool:
    return isinstance(value, str) and bool(_HEX.match(value))


def _legacy_colors() -> dict[str, str]:
    """Colori del vecchio theme.toml, per non perdere le personalizzazioni."""
    try:
        data = tomllib.loads((config_dir() / "theme.toml").read_text())
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    section = data.get("colors")
    if not isinstance(section, dict):
        return {}
    return {name: value for name, value in section.items() if name in COLORS and _is_hex(value)}


def _template(colors: dict[str, str]) -> str:
    views = ", ".join(f'"{name}"' for name in DEFAULT_VIEWS)
    lines = [
        "# Configurazione di pld. Le modifiche si vedono al prossimo avvio.",
        "# Cancella una riga per tornare al valore predefinito.",
        "",
        "[layout]",
        f"queue_width = {DEFAULT_QUEUE_WIDTH}  # larghezza della coda in % (da 10 a 80); la libreria occupa il resto",
        "",
        "[views]",
        "# Viste attive, nell'ordine delle schede. La prima è quella di partenza.",
        '# Disponibili: "album", "artist", "all" (brani), "online"',
        f"enabled = [{views}]",
        "",
        "[playback]",
        f"seek_seconds = {DEFAULT_SEEK_SECONDS}  # di quanti secondi saltano le frecce ← → (da 1 a 120)",
        f"volume_step = {DEFAULT_VOLUME_STEP}  # di quanto cambiano + e − il volume, in punti percentuali (da 1 a 50)",
        "",
        "[download]",
        f'format = "{DEFAULT_DOWNLOAD_FORMAT}"  # "mp3", "m4a" oppure "opus" (m4a e opus non ricodificano: qualità originale di YouTube)',
        f"mp3_bitrate = {DEFAULT_MP3_BITRATE}  # solo per mp3, in kbps (da 64 a 320)",
        "",
        "[notifications]",
        "enabled = true  # notifica desktop quando parte un brano (serve notify-send, pacchetto libnotify)",
        "cover = true    # includi la copertina dell'album, se la trova",
        f"timeout_seconds = {DEFAULT_NOTIFY_TIMEOUT}  # quanto resta visibile (da 1 a 60); alcuni ambienti la ignorano",
        "",
        "[keys]",
        "# Tasti, con i nomi di Textual: a, A, /, left, right, up, down, ctrl+d, f1, question_mark...",
        '# Più tasti per la stessa azione, separati da virgola: "question_mark,f1".',
        *[f'{name} = "{key}"  # {description}' for name, (key, description) in KEYS.items()],
        "",
        "[colors]",
        "# Colori in formato #rrggbb",
    ]
    for name, (_, description) in COLORS.items():
        lines.append(f'{name} = "{colors[name]}"  # {description}')
    return "\n".join(lines) + "\n"


def _section(data: dict, name: str, allowed: set[str] | None, warnings: list[str]) -> dict:
    section = data.get(name, {})
    if not isinstance(section, dict):
        warnings.append(f"[{name}] deve essere una sezione")
        return {}
    if allowed is not None:
        for key in section:
            if key not in allowed:
                warnings.append(f"{name}.{key}: opzione sconosciuta")
    return section


def _int_option(
    section: dict, key: str, default: int, low: int, high: int, warnings: list[str], prefix: str
) -> int:
    """Un intero tra low e high; se manca o è sbagliato, il valore predefinito."""
    if key not in section:
        return default
    value = section[key]
    if isinstance(value, int) and not isinstance(value, bool) and low <= value <= high:
        return value
    warnings.append(f"{prefix}.{key}: {value!r} non valido (serve un numero intero da {low} a {high})")
    return default


def _valid_key(value) -> bool:
    if not isinstance(value, str):
        return False
    tokens = [token.strip() for token in value.split(",")]
    return all(token and not any(c.isspace() for c in token) for token in tokens)


def _bool_option(section: dict, key: str, default: bool, warnings: list[str], prefix: str) -> bool:
    """true o false; se manca o è sbagliato, il valore predefinito."""
    if key not in section:
        return default
    value = section[key]
    if isinstance(value, bool):
        return value
    warnings.append(f"{prefix}.{key}: {value!r} non valido (serve true o false)")
    return default


def _parse(data: dict, warnings: list[str]) -> SimpleNamespace:
    colors = {name: default for name, (default, _) in COLORS.items()}
    for name, value in _section(data, "colors", None, warnings).items():
        if name not in colors:
            warnings.append(f"colors.{name}: colore sconosciuto")
        elif not _is_hex(value):
            warnings.append(f"colors.{name}: {value!r} non è un colore #rrggbb")
        else:
            colors[name] = value

    queue_width = DEFAULT_QUEUE_WIDTH
    layout = _section(data, "layout", {"queue_width"}, warnings)
    if "queue_width" in layout:
        value = layout["queue_width"]
        if isinstance(value, int) and not isinstance(value, bool) and 10 <= value <= 80:
            queue_width = value
        else:
            warnings.append(
                f"layout.queue_width: {value!r} non valido (serve un numero intero da 10 a 80)"
            )

    views = list(DEFAULT_VIEWS)
    section = _section(data, "views", {"enabled"}, warnings)
    if "enabled" in section:
        value = section["enabled"]
        if isinstance(value, list) and all(isinstance(v, str) for v in value):
            views = list(dict.fromkeys(value))  # senza doppioni, stesso ordine
        else:
            warnings.append('views.enabled: serve una lista di nomi, per esempio ["album", "online"]')

    playback = _section(data, "playback", {"seek_seconds", "volume_step"}, warnings)
    seek_seconds = _int_option(playback, "seek_seconds", DEFAULT_SEEK_SECONDS, 1, 120, warnings, "playback")
    volume_step = _int_option(playback, "volume_step", DEFAULT_VOLUME_STEP, 1, 50, warnings, "playback")

    download = _section(data, "download", {"format", "mp3_bitrate"}, warnings)
    audio_format = DEFAULT_DOWNLOAD_FORMAT
    if "format" in download:
        if download["format"] in DOWNLOAD_FORMATS:
            audio_format = download["format"]
        else:
            warnings.append(
                f"download.format: {download['format']!r} non valido "
                f"(scegli tra {', '.join(DOWNLOAD_FORMATS)})"
            )
    mp3_bitrate = _int_option(download, "mp3_bitrate", DEFAULT_MP3_BITRATE, 64, 320, warnings, "download")

    notifications = _section(data, "notifications", {"enabled", "cover", "timeout_seconds"}, warnings)
    notify_enabled = _bool_option(notifications, "enabled", True, warnings, "notifications")
    notify_cover = _bool_option(notifications, "cover", True, warnings, "notifications")
    notify_timeout = _int_option(
        notifications, "timeout_seconds", DEFAULT_NOTIFY_TIMEOUT, 1, 60, warnings, "notifications"
    )

    keys = {name: default for name, (default, _) in KEYS.items()}
    for name, value in _section(data, "keys", None, warnings).items():
        if name not in keys:
            warnings.append(f"keys.{name}: azione sconosciuta")
        elif not _valid_key(value):
            warnings.append(
                f'keys.{name}: {value!r} non valido (serve il nome di un tasto, per esempio "p", "ctrl+d" o "left")'
            )
        else:
            keys[name] = ",".join(token.strip() for token in value.split(","))
    warnings.extend(find_conflicts(keys))

    return SimpleNamespace(
        queue_width=queue_width,
        keys=keys,
        notifications=SimpleNamespace(
            enabled=notify_enabled, cover=notify_cover, timeout_seconds=notify_timeout
        ),
        views=views,
        download=SimpleNamespace(format=audio_format, mp3_bitrate=mp3_bitrate),
        playback=SimpleNamespace(seek_seconds=seek_seconds, volume_step=volume_step),
        colors=SimpleNamespace(**colors),
    )


@functools.cache
def load_settings() -> tuple[SimpleNamespace, list[str]]:
    """Restituisce (impostazioni, avvisi). Un file rotto non solleva errori."""
    warnings: list[str] = []
    path = settings_path()
    defaults = {name: default for name, (default, _) in COLORS.items()}

    if path.exists():
        try:
            text = path.read_text()
        except OSError as e:
            warnings.append(f"config.toml non leggibile ({e}): uso i valori predefiniti")
            text = ""
    else:
        text = _template({**defaults, **_legacy_colors()})
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        except OSError:
            pass  # non riesco a scrivere: uso comunque questi valori

    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        warnings.append(f"config.toml non valido ({e}): uso i valori predefiniti")
        data = {}
    return _parse(data, warnings), warnings
