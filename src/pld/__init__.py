from pathlib import Path
import asyncio

from .text import fmt_time
from .library import Track, search
from .player import Player
from . import config
from .scanner import AUDIO_EXTS, scan
import argparse

def ask_music_dir(current: Path | None) -> Path:
    default = current or Path.home() / "Music"
    while True:
        raw = input(f"Music folder [{default}]: ").strip()
        path = Path(raw or default).expanduser().resolve()
        if path.is_dir():
            return path
        print(f"'{path}' does not exist or is not a folder.")


def count_audio(path: Path) -> int:
    return sum(1 for p in path.rglob("*") if p.suffix.lower() in AUDIO_EXTS)

async def play_cli(tracks: list[Track]) -> None:
    names = {t.path: f"{t.artist} — {t.title}" for t in tracks}
    shown = None

    def changed() -> None:
        nonlocal shown
        if player.path and player.path != shown:
            shown = player.path
            print(f"\n▶ {names.get(player.path, player.path)}")

    player = Player(on_change=changed)
    await player.start()
    try:
        await player.play([t.path for t in tracks])
        print("p pause | n next | b back | f +10s | r -10s | v 0-100 | i info | q quit")
        while True:
            try:
                cmd = (await asyncio.to_thread(input, "> ")).split()
            except EOFError:
                break
            if not cmd:
                continue
            key, *rest = cmd
            try:
                if key == "q":
                    break
                elif key == "p":
                    await player.toggle_pause()
                elif key == "n":
                    await player.next()
                elif key == "b":
                    await player.prev()
                elif key == "f":
                    await player.seek(10)
                elif key == "r":
                    await player.seek(-10)
                elif key == "v" and rest:
                    await player.set_volume(int(rest[0]))
                elif key == "i":
                    state = " (paused)" if player.paused else ""
                    print(f"{fmt_time(player.position)} / {fmt_time(player.duration)}{state}")
                else:
                    print("unknown command")
            except (RuntimeError, ValueError) as e:
                print(e)
    finally:
        await player.close()

def run_genres(step: str | None, music_dir: Path) -> None:
    from collections import Counter

    from . import genres

    if step is None:
        def progress(i: int, total: int, row: "genres.Row") -> None:
            print(f"[{i}/{total}] {row.album_artist} — {row.album}: {row.genre or '-'} ({row.source})", flush=True)

        previous: list[genres.Row] = []
        if genres.preview_path().exists():
            try:
                previous = genres.read_preview()
                print("Keeping the existing preview (and your edits); asking again only for errors.")
            except ValueError as error:
                print(f"{error}\nFix or delete it, then run 'pld genres' again.")
                return
        print("Looking up genres on MusicBrainz (about 2 s per album)...")
        rows = genres.build_preview(music_dir, progress=progress, previous=previous)
        path = genres.write_preview(rows)
        counts = Counter(row.source for row in rows)
        print(f"\n{len(rows)} albums: {counts['album']} by album, {counts['artist']} by artist, "
              f"{counts['not found']} not found, {counts['error']} errors.")
        if counts["error"]:
            print("MusicBrainz did not answer for some albums: run 'pld genres' again to retry only those.")
        print(f"Preview: {path}\nCheck it (edit any genre you like), then run: pld genres apply")
    elif step == "apply":
        if not genres.preview_path().exists():
            print("No preview yet: run 'pld genres' first.")
            return
        try:
            rows = genres.read_preview()
            missing = genres.unmatched(rows)
            written, skipped = genres.apply(rows, music_dir)
        except ValueError as error:  # preview without TABs, damaged undo log
            print(f"Nothing was changed: {error}")
            return
        print(f"Genre written to {written} files, {skipped} skipped. To go back: pld genres undo")
        if missing:
            print(f"{len(missing)} lines of the preview match no album in the library (names edited?):")
            for row in missing:
                print(f"  {row.album_artist} — {row.album}")
    else:
        if not genres.undo_path().exists():
            print("Nothing to undo.")
            return
        try:
            restored, skipped = genres.undo(music_dir)
        except ValueError as error:
            print(f"Nothing was changed: {error}")
            return
        print(f"Genre removed from {restored} files. {skipped} skipped "
              "(genre changed since 'apply', or file not reachable: run undo again later for those).")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pld")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("config", help="choose the music folder")
    sub.add_parser("scan", help="index the library")
    sub.add_parser("settings", help="show where the configuration file is")
    sub.add_parser("genres", help="add a genre to the songs that have none (from MusicBrainz)").add_argument(
        "step", nargs="?", choices=["apply", "undo"], help="apply the reviewed preview, or undo it"
    )
    for name, help_text in (("search", "search the library"), ("play", "play the results of a search")):
        sub.add_parser(name, help=help_text).add_argument("query", nargs="*")
    return parser


def main() -> None:
    args = build_parser().parse_args()

    cfg = config.load()
    if args.cmd == "config":
        current = Path(cfg["music_dir"]) if "music_dir" in cfg else None
        if current:
            print(f"Current folder: {current}")
        path = ask_music_dir(current)
        cfg["music_dir"] = str(path)
        config.save(cfg)
        print(f"Saved. Found {count_audio(path)} audio files in {path}")
    elif args.cmd == "scan":
        if "music_dir" not in cfg:
            print("No music folder set: run 'pld config' first.")
            return
        added, updated, removed = scan(Path(cfg["music_dir"]))
        print(f"Added {added}, updated {updated}, removed {removed}.")
    elif args.cmd == "search":
        results = search(" ".join(args.query))
        for t in results:
            print(f"{t.artist} — {t.album} — {t.track:02d} {t.title}")
        print(f"{len(results)} results")
    elif args.cmd == "play":
        tracks = search(" ".join(args.query), limit=500)
        if not tracks:
            print("No results.")
            return
        asyncio.run(play_cli(tracks))
    elif args.cmd == "genres":
        if "music_dir" not in cfg:
            print("No music folder set: run 'pld config' first.")
            return
        run_genres(args.step, Path(cfg["music_dir"]))
    elif args.cmd == "settings":
        from .settings import load_settings, settings_path

        load_settings()  # creates it if it does not exist
        print(settings_path())
    else:
        from .tui import PldApp

        PldApp().run()
