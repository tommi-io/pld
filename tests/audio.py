"""Tiny audio files for tag tests: no ffmpeg needed."""

from pathlib import Path

# 20 silent MPEG-1 Layer III frames (128 kbps, 44.1 kHz): enough for mutagen to read it as MP3
_MP3 = (b"\xff\xfb\x90\x64" + b"\x00" * 413) * 20


def make_mp3(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_MP3)
    return path
