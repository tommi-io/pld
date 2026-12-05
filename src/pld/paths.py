"""Platform-specific locations and file-name rules.

Linux and macOS keep the XDG-style folders (~/.config/pld and ~/.cache/pld).
Windows uses %APPDATA% and %LOCALAPPDATA%.
"""

import os
import re
import sys
import tempfile
from pathlib import Path


def is_windows() -> bool:
    # read at call time, so tests can simulate other platforms
    return sys.platform == "win32"


def config_dir() -> Path:
    """Where config.toml (hand-edited) and config.json (written by pld) live."""
    if is_windows():
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return base / "pld"


def cache_dir() -> Path:
    """Where the library index and the cover cache live. Safe to delete: it is rebuilt."""
    if is_windows():
        base = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return base / "pld" / "cache"
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "pld"


def mpv_endpoint() -> str:
    """Where mpv's IPC listens: a named pipe on Windows, a Unix socket elsewhere.

    The process id makes it unique, so two running instances never collide.
    """
    name = f"pld-mpv-{os.getpid()}"
    if is_windows():
        return rf"\\.\pipe\{name}"
    runtime = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
    return str(Path(runtime) / f"{name}.sock")


_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
# device names that Windows does not allow as a file name (with or without extension)
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def safe_filename(name: str, fallback: str = "_") -> str:
    """A name that is valid as a file or folder name: 'AC/DC' -> 'AC_DC'.

    The forbidden characters are replaced everywhere, so a library can be copied
    between systems. The Windows-only rules (reserved names, shorter limit because
    of the 260-character path limit) apply only on Windows.
    """
    limit = 70 if is_windows() else 120
    cleaned = _BAD_CHARS.sub("_", name).strip(" .")[:limit].rstrip(" .")
    if is_windows() and cleaned.split(".")[0].upper() in _RESERVED:
        cleaned = "_" + cleaned
    return cleaned or fallback
