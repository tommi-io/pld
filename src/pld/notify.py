"""Desktop notifications when a song starts.

Linux uses notify-send (package libnotify); Windows uses the winotify package.

The cover is looked up in the file's tags first, then in cover.jpg, folder.png...
in the song's folder. A cover found in the tags is saved in the cache folder, because
the notification tools want the path of an image file.
"""

import asyncio
import base64
import hashlib
import html
import shutil
import sys
from pathlib import Path

from . import paths

FOLDER_NAMES = ("cover", "folder", "front", "album", "albumart")
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
KEEP_COVERS = 40  # how many covers to keep in the cache


def cache_dir() -> Path:
    return paths.cache_dir() / "covers"


def available() -> tuple[bool, str]:
    """(usable, hint if it is not). Linux needs notify-send, Windows needs winotify."""
    if sys.platform == "win32":
        try:
            import winotify  # noqa: F401
        except ImportError:
            return False, "the winotify package is missing (uv add winotify)"
        return True, ""
    if shutil.which("notify-send") is None:
        return False, "notify-send not found (Fedora: sudo dnf install libnotify)"
    return True, ""


def _embedded(path: str) -> bytes | None:
    """The cover embedded in the file (MP3, FLAC, M4A, Ogg/Opus)."""
    try:
        import mutagen
        from mutagen.flac import Picture
    except ImportError:
        return None

    try:
        audio = mutagen.File(path)
    except Exception:
        return None
    if audio is None:
        return None

    pictures = getattr(audio, "pictures", None)  # FLAC
    if pictures:
        return pictures[0].data

    tags = audio.tags
    if tags is None:
        return None

    if hasattr(tags, "getall"):  # MP3 (ID3): APIC frame, preferably the "front cover"
        frames = sorted(tags.getall("APIC"), key=lambda f: f.type != 3)
        if frames:
            return frames[0].data

    covr = tags.get("covr")  # M4A: covr atom
    if covr:
        return bytes(covr[0])

    blocks = tags.get("metadata_block_picture")  # Ogg/Opus: a FLAC picture in base64
    if blocks:
        try:
            return Picture(base64.b64decode(blocks[0])).data
        except Exception:
            return None
    return None


def _folder_image(path: str) -> Path | None:
    """cover.jpg, folder.png... in the song's folder."""
    try:
        files = {p.name.lower(): p for p in Path(path).parent.iterdir() if p.is_file()}
    except OSError:
        return None
    for stem in FOLDER_NAMES:
        for ext in IMAGE_EXTS:
            found = files.get(stem + ext)
            if found is not None:
                return found
    return None


def _extension(data: bytes) -> str:
    if data.startswith(b"\x89PNG"):
        return ".png"
    if data.startswith(b"GIF8"):
        return ".gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    return ".jpg"


def _prune(folder: Path) -> None:
    files = sorted(folder.glob("*"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[KEEP_COVERS:]:
        try:
            old.unlink()
        except OSError:
            pass


def _cache_cover(data: bytes) -> Path | None:
    folder = cache_dir()
    destination = folder / f"{hashlib.sha1(data).hexdigest()[:16]}{_extension(data)}"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        if not destination.exists():
            destination.write_bytes(data)
            _prune(folder)
    except OSError:
        return None
    return destination


def cover_file(track_path: str) -> Path | None:
    """The cover image file for this song, if there is one."""
    data = _embedded(track_path)
    if data:
        return _cache_cover(data)
    return _folder_image(track_path)


class Notifier:
    def __init__(self, enabled: bool, with_cover: bool, timeout_seconds: int) -> None:
        self.enabled = enabled
        self.with_cover = with_cover
        self.timeout_ms = timeout_seconds * 1000
        self._last_id: str | None = None  # to replace the previous notification (Linux)

    async def show(self, title: str, artist: str, album: str, path: str) -> str | None:
        """Show the notification. Returns an error message, or None if it went well."""
        if not self.enabled:
            return None

        icon = None
        if self.with_cover:
            try:
                icon = await asyncio.to_thread(cover_file, path)
            except Exception:
                icon = None

        if sys.platform == "win32":
            return await self._show_windows(title, artist, album, icon)
        return await self._show_notify_send(title, artist, album, icon)

    async def _show_notify_send(self, title: str, artist: str, album: str, icon: Path | None) -> str | None:
        body = f"{artist}\n{album}" if album else artist
        args = [
            "notify-send",
            "-a", "pld",
            "-p",  # print the id: the next notification replaces this one instead of piling up
            "-t", str(self.timeout_ms),
            "-h", "boolean:transient:true",  # do not keep it in the notification history
            "-i", str(icon) if icon else "audio-x-generic",
        ]
        if self._last_id:
            args += ["-r", self._last_id]
        args += ["--", title, html.escape(body, quote=False)]  # "--": a title starting with "-" is fine

        try:
            process = await asyncio.create_subprocess_exec(
                *args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            out, err = await asyncio.wait_for(process.communicate(), timeout=5)
        except FileNotFoundError:
            self.enabled = False
            return "notify-send not found: install libnotify (Fedora: sudo dnf install libnotify)"
        except TimeoutError:
            process.kill()
            return "notify-send is not responding"

        if process.returncode != 0:
            self._last_id = None
            return f"notify-send: {err.decode(errors='replace').strip()[:100]}"
        text = out.decode(errors="replace").strip()
        self._last_id = text if text.isdigit() else None
        return None

    async def _show_windows(self, title: str, artist: str, album: str, icon: Path | None) -> str | None:
        try:
            from winotify import Notification
        except ImportError:
            self.enabled = False
            return "the winotify package is missing (uv add winotify)"

        body = f"{artist}\n{album}" if album else artist

        def send() -> None:
            # winotify runs PowerShell to raise a toast: do it off the event loop
            toast = Notification(
                app_id="pld",
                title=title,
                msg=body,
                icon=str(icon) if icon else "",
                duration="short",  # timeout_seconds does not apply: Windows decides
            )
            toast.show()

        try:
            await asyncio.to_thread(send)
        except Exception as e:
            return f"notification failed: {e}"[:120]
        return None
