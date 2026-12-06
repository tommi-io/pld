"""pld settings: config.toml in the config folder (meant to be edited by hand).

Linux and macOS: ~/.config/pld/. Windows: %APPDATA%\\pld\\.
"""

import functools
import re
import tomllib
from pathlib import Path
from types import SimpleNamespace

from .keys import KEYS, find_conflicts
from .paths import config_dir

# name: (default value, description that ends up in the file)
COLORS = {
    "background": ("#000000", "background of the whole app"),
    "text": ("#a0a0a0", "normal text"),
    "text_bright": ("#d0d0d0", "titles, headers, the song that is playing"),
    "highlight": ("#ffffff", "active tab, keys in the commands panel, selected row"),
    "text_dim": ("#6a6a6a", "names of the inactive tabs"),
    "muted": ("#555555", "secondary text (hints, 'nothing playing')"),
    "border": ("#555555", "panel borders"),
    "border_focus": ("#a0a0a0", "border of the focused panel"),
    "selection": ("#2a2a2a", "background of the selected row and the active tab"),
    "bar_fill": ("#d0d0d0", "played part of the progress bar"),
    "bar_empty": ("#444444", "part still to be played"),
}

GENRE_STYLES = ("specific", "simple")
DEFAULT_VIEWS = ["album", "artist", "genre", "playlists", "all", "online"]
DEFAULT_QUEUE_WIDTH = 33
DEFAULT_PLAYLISTS_FOLDER = "Playlists"
DEFAULT_SEEK_SECONDS = 10
DEFAULT_VOLUME_STEP = 5
DEFAULT_DOWNLOAD_FORMAT = "mp3"
DEFAULT_MP3_BITRATE = 256
DEFAULT_NOTIFY_TIMEOUT = 5
DOWNLOAD_FORMATS = ("mp3", "m4a", "opus")

_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def settings_path() -> Path:
    return config_dir() / "config.toml"


def _is_hex(value) -> bool:
    return isinstance(value, str) and bool(_HEX.match(value))


def _legacy_colors() -> dict[str, str]:
    """Colors from the old theme.toml, so existing customizations are not lost."""
    try:
        data = tomllib.loads((config_dir() / "theme.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    section = data.get("colors")
    if not isinstance(section, dict):
        return {}
    return {name: value for name, value in section.items() if name in COLORS and _is_hex(value)}


def _template(colors: dict[str, str]) -> str:
    views = ", ".join(f'"{name}"' for name in DEFAULT_VIEWS)
    lines = [
        "# pld configuration. Changes take effect on the next start.",
        "# Delete a line to get its default back.",
        "",
        "[layout]",
        f"queue_width = {DEFAULT_QUEUE_WIDTH}  # width of the queue in % (10 to 80); the library takes the rest",
        "",
        "[views]",
        "# Active views, in tab order. The first one is the start view.",
        '# Available: "album", "artist", "genre", "playlists", "all" (songs), "online"',
        f"enabled = [{views}]",
        "",
        "[playback]",
        f"seek_seconds = {DEFAULT_SEEK_SECONDS}  # seconds skipped by the ← → keys (1 to 120)",
        f"volume_step = {DEFAULT_VOLUME_STEP}  # how much + and − change the volume, in percentage points (1 to 50)",
        "resume = true  # reopen with the last queue, song and position (paused)",
        "media_keys = true  # Linux: media keys, desktop controls and playerctl drive pld (MPRIS)",
        "",
        "[download]",
        f'format = "{DEFAULT_DOWNLOAD_FORMAT}"  # "mp3", "m4a" or "opus" (m4a and opus are not re-encoded: original YouTube quality)',
        f"mp3_bitrate = {DEFAULT_MP3_BITRATE}  # mp3 only, in kbps (64 to 320)",
        "genres = false  # look up the album's genre on MusicBrainz when downloading",
        "",
        "[genres]",
        'style = "specific"  # "specific" (Progressive Rock, Big Beat…) or "simple" (Rock, Electronic…) in the Genres view',
        "# [genres.groups]",
        '# "New Wave" = "Rock"  # where a genre goes in the simple style',
        "",
        "[playlists]",
        f'folder = "{DEFAULT_PLAYLISTS_FOLDER}"  # where the .m3u8 files live: relative to the music folder, or an absolute path',
        "allow_duplicates = false  # allow the same song twice in one playlist",
        "",
        "[notifications]",
        "enabled = true  # desktop notification when a song starts (Linux: notify-send from libnotify; Windows: the winotify package)",
        "cover = true    # include the album cover, if found",
        f"timeout_seconds = {DEFAULT_NOTIFY_TIMEOUT}  # how long it stays visible (1 to 60); some desktops ignore it",
        "",
        "[keys]",
        "# Keys, using Textual's key names: a, A, /, left, right, up, down, ctrl+d, f1, question_mark...",
        '# Several keys for one action, separated by commas: "question_mark,f1".',
        *[f'{name} = "{key}"  # {description}' for name, (key, description) in KEYS.items()],
        "",
        "[colors]",
        "# Colors in #rrggbb format",
    ]
    for name, (_, description) in COLORS.items():
        lines.append(f'{name} = "{colors[name]}"  # {description}')
    return "\n".join(lines) + "\n"


def _section(data: dict, name: str, allowed: set[str] | None, warnings: list[str]) -> dict:
    section = data.get(name, {})
    if not isinstance(section, dict):
        warnings.append(f"[{name}] must be a section")
        return {}
    if allowed is not None:
        for key in section:
            if key not in allowed:
                warnings.append(f"{name}.{key}: unknown option")
    return section


def _int_option(
    section: dict, key: str, default: int, low: int, high: int, warnings: list[str], prefix: str
) -> int:
    """An integer between low and high; the default if it is missing or wrong."""
    if key not in section:
        return default
    value = section[key]
    if isinstance(value, int) and not isinstance(value, bool) and low <= value <= high:
        return value
    warnings.append(f"{prefix}.{key}: {value!r} is not valid (needs an integer from {low} to {high})")
    return default


def _valid_key(value) -> bool:
    if not isinstance(value, str):
        return False
    tokens = [token.strip() for token in value.split(",")]
    return all(token and not any(c.isspace() for c in token) for token in tokens)


def _bool_option(section: dict, key: str, default: bool, warnings: list[str], prefix: str) -> bool:
    """true or false; the default if it is missing or wrong."""
    if key not in section:
        return default
    value = section[key]
    if isinstance(value, bool):
        return value
    warnings.append(f"{prefix}.{key}: {value!r} is not valid (needs true or false)")
    return default


def _parse(data: dict, warnings: list[str]) -> SimpleNamespace:
    colors = {name: default for name, (default, _) in COLORS.items()}
    for name, value in _section(data, "colors", None, warnings).items():
        if name not in colors:
            warnings.append(f"colors.{name}: unknown color")
        elif not _is_hex(value):
            warnings.append(f"colors.{name}: {value!r} is not a #rrggbb color")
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
                f"layout.queue_width: {value!r} is not valid (needs an integer from 10 to 80)"
            )

    views = list(DEFAULT_VIEWS)
    section = _section(data, "views", {"enabled"}, warnings)
    if "enabled" in section:
        value = section["enabled"]
        if isinstance(value, list) and all(isinstance(v, str) for v in value):
            views = list(dict.fromkeys(value))  # no duplicates, same order
        else:
            warnings.append('views.enabled: needs a list of names, for example ["album", "online"]')

    playback = _section(data, "playback", {"seek_seconds", "volume_step", "resume", "media_keys"}, warnings)
    seek_seconds = _int_option(playback, "seek_seconds", DEFAULT_SEEK_SECONDS, 1, 120, warnings, "playback")
    volume_step = _int_option(playback, "volume_step", DEFAULT_VOLUME_STEP, 1, 50, warnings, "playback")
    resume = _bool_option(playback, "resume", True, warnings, "playback")
    media_keys = _bool_option(playback, "media_keys", True, warnings, "playback")

    download = _section(data, "download", {"format", "mp3_bitrate", "genres"}, warnings)
    audio_format = DEFAULT_DOWNLOAD_FORMAT
    if "format" in download:
        if download["format"] in DOWNLOAD_FORMATS:
            audio_format = download["format"]
        else:
            warnings.append(
                f"download.format: {download['format']!r} is not valid "
                f"(choose from {', '.join(DOWNLOAD_FORMATS)})"
            )
    mp3_bitrate = _int_option(download, "mp3_bitrate", DEFAULT_MP3_BITRATE, 64, 320, warnings, "download")
    download_genres = _bool_option(download, "genres", False, warnings, "download")

    genres = _section(data, "genres", {"style", "groups"}, warnings)
    genre_style = "specific"
    if "style" in genres:
        if genres["style"] in GENRE_STYLES:
            genre_style = genres["style"]
        else:
            warnings.append(
                f"genres.style: {genres['style']!r} is not valid (choose from {', '.join(GENRE_STYLES)})"
            )
    genre_groups: dict[str, str] = {}
    if "groups" in genres:
        if isinstance(genres["groups"], dict):
            for specific, broad in genres["groups"].items():
                if isinstance(broad, str) and broad.strip():
                    genre_groups[specific] = broad.strip()
                else:
                    warnings.append(f"genres.groups: {specific!r} needs a genre name in quotes")
        else:
            warnings.append('genres.groups: needs a table, for example [genres.groups] "New Wave" = "Rock"')

    playlists = _section(data, "playlists", {"folder", "allow_duplicates"}, warnings)
    playlists_folder = DEFAULT_PLAYLISTS_FOLDER
    if "folder" in playlists:
        value = playlists["folder"]
        if isinstance(value, str) and value.strip() and "\x00" not in value:
            playlists_folder = value.strip()
        else:
            warnings.append(f"playlists.folder: {value!r} is not valid (needs a folder name or path)")
    allow_duplicates = _bool_option(playlists, "allow_duplicates", False, warnings, "playlists")

    notifications = _section(data, "notifications", {"enabled", "cover", "timeout_seconds"}, warnings)
    notify_enabled = _bool_option(notifications, "enabled", True, warnings, "notifications")
    notify_cover = _bool_option(notifications, "cover", True, warnings, "notifications")
    notify_timeout = _int_option(
        notifications, "timeout_seconds", DEFAULT_NOTIFY_TIMEOUT, 1, 60, warnings, "notifications"
    )

    keys = {name: default for name, (default, _) in KEYS.items()}
    for name, value in _section(data, "keys", None, warnings).items():
        if name not in keys:
            warnings.append(f"keys.{name}: unknown action")
        elif not _valid_key(value):
            warnings.append(
                f'keys.{name}: {value!r} is not valid (needs a key name, for example "p", "ctrl+d" or "left")'
            )
        else:
            keys[name] = ",".join(token.strip() for token in value.split(","))
    warnings.extend(find_conflicts(keys))

    return SimpleNamespace(
        queue_width=queue_width,
        keys=keys,
        playlists=SimpleNamespace(folder=playlists_folder, allow_duplicates=allow_duplicates),
        notifications=SimpleNamespace(
            enabled=notify_enabled, cover=notify_cover, timeout_seconds=notify_timeout
        ),
        views=views,
        download=SimpleNamespace(format=audio_format, mp3_bitrate=mp3_bitrate, genres=download_genres),
        genres=SimpleNamespace(style=genre_style, groups=genre_groups),
        playback=SimpleNamespace(
            seek_seconds=seek_seconds, volume_step=volume_step, resume=resume,
            media_keys=media_keys,
        ),
        colors=SimpleNamespace(**colors),
    )


@functools.cache
def load_settings() -> tuple[SimpleNamespace, list[str]]:
    """Returns (settings, warnings). A broken file never raises an error."""
    warnings: list[str] = []
    path = settings_path()
    defaults = {name: default for name, (default, _) in COLORS.items()}

    if path.exists():
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as e:
            warnings.append(f"config.toml is not readable ({e}): using the defaults")
            text = ""
    else:
        text = _template({**defaults, **_legacy_colors()})
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        except OSError:
            pass  # cannot write the file: use these values anyway

    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        warnings.append(f"config.toml is not valid ({e}): using the defaults")
        data = {}
    return _parse(data, warnings), warnings
