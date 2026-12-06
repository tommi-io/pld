import base64
import dataclasses
import re
import shutil
import tempfile
import urllib.request
from collections.abc import Callable
from pathlib import Path

from mutagen.easyid3 import EasyID3
from mutagen.flac import Picture
from mutagen.id3 import APIC, ID3, ID3NoHeaderError
from mutagen.mp4 import MP4, MP4Cover
from mutagen.oggopus import OggOpus

from .musicbrainz import album_genre
from .online import TrackInfo
from .paths import safe_filename
from .scanner import AUDIO_EXTS
from .settings import load_settings

D = load_settings()[0].download

# format name: (which audio to ask yt-dlp for, codec/extension of the final file)
# m4a and opus are not re-encoded: ffmpeg copies the audio as it is on YouTube
FORMATS = {
    "mp3": ("bestaudio/best", "mp3"),
    "m4a": ("bestaudio[ext=m4a]/bestaudio/best", "m4a"),
    "opus": ("bestaudio/best", "opus"),
}

class _Silent:
    """yt-dlp must not write to the terminal: the TUI is using it."""

    def debug(self, msg): ...
    def info(self, msg): ...
    def warning(self, msg): ...
    def error(self, msg): ...


def safe(name: str) -> str:
    """A valid file or folder name: 'AC/DC' -> 'AC_DC'."""
    return safe_filename(name)


def fetch_cover(url: str) -> bytes | None:
    if not url:
        return None
    big = re.sub(r"=w\d+-h\d+", "=w1000-h1000", url)  # larger version
    for candidate in dict.fromkeys([big, url]):
        try:
            with urllib.request.urlopen(candidate, timeout=15) as response:
                return response.read()
        except Exception:
            continue
    return None  # no cover: that is not an error


def _mime(cover: bytes) -> str:
    return "image/png" if cover.startswith(b"\x89PNG") else "image/jpeg"


# --- tags, one format at a time ---
def _tag_mp3(path: Path, t: TrackInfo, cover: bytes | None) -> None:
    try:
        tags = EasyID3(path)
    except ID3NoHeaderError:
        tags = EasyID3()
    tags["title"] = t.title
    tags["artist"] = t.artists
    tags["albumartist"] = t.album_artist
    tags["album"] = t.album
    if t.genre:
        tags["genre"] = t.genre
    if t.year:
        tags["date"] = t.year
    if t.number:
        tags["tracknumber"] = f"{t.number}/{t.total}" if t.total else str(t.number)
    tags.save(path, v2_version=3)

    if cover:
        id3 = ID3(path)
        id3.delall("APIC")
        id3.add(APIC(encoding=3, mime=_mime(cover), type=3, desc="Cover", data=cover))
        id3.save(path, v2_version=3)


def _tag_m4a(path: Path, t: TrackInfo, cover: bytes | None) -> None:
    audio = MP4(path)
    if audio.tags is None:
        audio.add_tags()
    audio["\xa9nam"] = [t.title]
    audio["\xa9ART"] = [t.artists]
    audio["aART"] = [t.album_artist]
    audio["\xa9alb"] = [t.album]
    if t.genre:
        audio["\xa9gen"] = [t.genre]
    if t.year:
        audio["\xa9day"] = [t.year]
    if t.number:
        audio["trkn"] = [(t.number, t.total)]
    if cover:
        image_format = MP4Cover.FORMAT_PNG if _mime(cover) == "image/png" else MP4Cover.FORMAT_JPEG
        audio["covr"] = [MP4Cover(cover, imageformat=image_format)]
    audio.save()


def _tag_opus(path: Path, t: TrackInfo, cover: bytes | None) -> None:
    audio = OggOpus(path)
    audio["title"] = [t.title]
    audio["artist"] = [t.artists]
    audio["albumartist"] = [t.album_artist]
    audio["album"] = [t.album]
    if t.genre:
        audio["genre"] = [t.genre]
    if t.year:
        audio["date"] = [t.year]
    if t.number:
        audio["tracknumber"] = [str(t.number)]
        if t.total:
            audio["tracktotal"] = [str(t.total)]
    if cover:
        picture = Picture()
        picture.type = 3  # front cover
        picture.mime = _mime(cover)
        picture.desc = "Cover"
        picture.data = cover
        audio["metadata_block_picture"] = [base64.b64encode(picture.write()).decode("ascii")]
    audio.save()


_TAGGERS = {".mp3": _tag_mp3, ".m4a": _tag_m4a, ".opus": _tag_opus}


def write_tags(path: Path, t: TrackInfo, cover: bytes | None) -> None:
    _TAGGERS[path.suffix.lower()](path, t, cover)


# --- download ---
def _existing(folder: Path, stem: str) -> Path | None:
    """Is the song already there, in any format?"""
    for ext in sorted(AUDIO_EXTS):
        candidate = folder / f"{stem}{ext}"
        if candidate.exists():
            return candidate
    return None


def _fetch_audio(t: TrackInfo, tmp: Path) -> Path:
    """Download the song's audio from YouTube into tmp, converted to the chosen format."""
    source_format, codec = FORMATS[D.format]
    postprocessor = {"key": "FFmpegExtractAudio", "preferredcodec": codec}
    if codec == "mp3":
        postprocessor["preferredquality"] = str(D.mp3_bitrate)  # kbps

    options = {
        "format": source_format,
        "outtmpl": str(tmp / "%(id)s.%(ext)s"),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "logger": _Silent(),
        "postprocessors": [postprocessor],
    }
    # imported here, not at the top: yt-dlp is slow to load and only downloads need it
    from yt_dlp import YoutubeDL

    with YoutubeDL(options) as ydl:
        ydl.download([f"https://music.youtube.com/watch?v={t.video_id}"])

    source = tmp / f"{t.video_id}.{codec}"
    if not source.exists():
        raise RuntimeError(f"{codec} file not produced (is ffmpeg installed and complete?)")
    return source


def _genre(t: TrackInfo, genres: dict[tuple[str, str], str]) -> str:
    """The album's genre, looked up once per album; "" when MusicBrainz cannot tell
    or the lookup is off ([download] genres = false)."""
    if not D.genres:
        return ""
    key = (t.album_artist, t.album)
    if key not in genres:
        try:
            genres[key] = album_genre(*key)[0]
        except Exception:
            genres[key] = ""  # no genre is not a reason to lose the download
    return genres[key]


def download_one(
    t: TrackInfo,
    music_dir: Path,
    covers: dict[str, bytes | None],
    genres: dict[tuple[str, str], str],
) -> Path:
    folder = music_dir / safe(t.album_artist) / safe(t.album)
    stem = safe(t.title)
    present = _existing(folder, stem)
    if present is not None:
        return present  # already downloaded (even in another format): no duplicates

    with tempfile.TemporaryDirectory(prefix="pld-") as tmp:
        source = _fetch_audio(t, Path(tmp))
        t = dataclasses.replace(t, genre=_genre(t, genres))
        if t.cover_url not in covers:  # one cover per album, downloaded once
            covers[t.cover_url] = fetch_cover(t.cover_url)
        write_tags(source, t, covers[t.cover_url])

        folder.mkdir(parents=True, exist_ok=True)
        dest = folder / f"{stem}{source.suffix}"
        shutil.move(source, dest)
    return dest


def download_tracks(
    tracks: list[TrackInfo],
    music_dir: Path,
    progress: Callable[[int, int, str], None],
    on_ready: Callable[[TrackInfo, Path], None] | None = None,
) -> tuple[int, list[str]]:
    """Download all the tracks. Returns (successes, error messages).

    on_ready is called as soon as a song is ready, without waiting for the others.
    """
    done = 0
    errors: list[str] = []
    covers: dict[str, bytes | None] = {}
    genres: dict[tuple[str, str], str] = {}
    for i, t in enumerate(tracks, 1):
        progress(i, len(tracks), t.title)
        try:
            path = download_one(t, music_dir, covers, genres)
        except Exception as e:
            errors.append(f"{t.title}: {e}")
            continue
        done += 1
        if on_ready:
            try:
                on_ready(t, path)
            except Exception as e:  # a problem with the queue does not stop the downloads
                errors.append(f"{t.title} (queue): {e}")
    return done, errors
