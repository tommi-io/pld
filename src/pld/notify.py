"""Notifiche desktop quando parte un brano (usa notify-send, del pacchetto libnotify).

La copertina viene cercata prima nei tag del file, poi in cover.jpg, folder.png...
nella cartella del brano. Se è nei tag, viene salvata in ~/.cache/pld/covers/
perché notify-send vuole il percorso di un file immagine.
"""

import asyncio
import base64
import hashlib
import html
import os
from pathlib import Path

FOLDER_NAMES = ("cover", "folder", "front", "album", "albumart")
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp")
KEEP_COVERS = 40  # quante copertine tenere nella cache


def cache_dir() -> Path:
    base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return base / "pld" / "covers"


def _embedded(path: str) -> bytes | None:
    """La copertina incorporata nel file (MP3, FLAC, M4A, Ogg/Opus)."""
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

    if hasattr(tags, "getall"):  # MP3 (ID3): frame APIC, meglio la "front cover"
        frames = sorted(tags.getall("APIC"), key=lambda f: f.type != 3)
        if frames:
            return frames[0].data

    covr = tags.get("covr")  # M4A: atom covr
    if covr:
        return bytes(covr[0])

    blocks = tags.get("metadata_block_picture")  # Ogg/Opus: immagine FLAC in base64
    if blocks:
        try:
            return Picture(base64.b64decode(blocks[0])).data
        except Exception:
            return None
    return None


def _folder_image(path: str) -> Path | None:
    """cover.jpg, folder.png... nella cartella del brano."""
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
    """Il file immagine della copertina per questo brano, se si trova."""
    data = _embedded(track_path)
    if data:
        return _cache_cover(data)
    return _folder_image(track_path)


class Notifier:
    def __init__(self, enabled: bool, with_cover: bool, timeout_seconds: int) -> None:
        self.enabled = enabled
        self.with_cover = with_cover
        self.timeout_ms = timeout_seconds * 1000
        self._last_id: str | None = None  # per sostituire la notifica precedente

    async def show(self, title: str, artist: str, album: str, path: str) -> str | None:
        """Mostra la notifica. Restituisce un messaggio d'errore, o None se è andata bene."""
        if not self.enabled:
            return None

        icon = None
        if self.with_cover:
            try:
                icon = await asyncio.to_thread(cover_file, path)
            except Exception:
                icon = None

        body = f"{artist}\n{album}" if album else artist
        args = [
            "notify-send",
            "-a", "pld",
            "-p",  # stampa l'id: la prossima notifica sostituisce questa invece di accumularsi
            "-t", str(self.timeout_ms),
            "-h", "boolean:transient:true",  # non resta nello storico delle notifiche
            "-i", str(icon) if icon else "audio-x-generic",
        ]
        if self._last_id:
            args += ["-r", self._last_id]
        args += ["--", title, html.escape(body, quote=False)]  # "--": un titolo che inizia con "-" è ok

        try:
            process = await asyncio.create_subprocess_exec(
                *args,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            out, err = await asyncio.wait_for(process.communicate(), timeout=5)
        except FileNotFoundError:
            self.enabled = False
            return "notify-send not found: install libnotify (sudo dnf install libnotify)"
        except TimeoutError:
            process.kill()
            return "notify-send is not responding"

        if process.returncode != 0:
            self._last_id = None
            return f"notify-send: {err.decode(errors='replace').strip()[:100]}"
        text = out.decode(errors="replace").strip()
        self._last_id = text if text.isdigit() else None
        return None
