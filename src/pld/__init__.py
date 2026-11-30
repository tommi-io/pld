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
        raw = input(f"Cartella della musica [{default}]: ").strip()
        path = Path(raw or default).expanduser().resolve()
        if path.is_dir():
            return path
        print(f"'{path}' non esiste o non è una cartella.")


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
        print("p pausa | n avanti | b indietro | f +10s | r -10s | v 0-100 | i info | q esci")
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
                    stato = " (in pausa)" if player.paused else ""
                    print(f"{fmt_time(player.position)} / {fmt_time(player.duration)}{stato}")
                else:
                    print("comando sconosciuto")
            except (RuntimeError, ValueError) as e:
                print(e)
    finally:
        await player.close()

def main() -> None:
    parser = argparse.ArgumentParser(prog="pld")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("config", help="scegli la cartella della musica")
    sub.add_parser("scan", help="indicizza la libreria")
    sub.add_parser("settings", help="mostra dove si trova il file di configurazione")
    p = sub.add_parser("search", help="cerca nella libreria")
    p = sub.add_parser("play", help="riproduci i risultati di una ricerca")
    p.add_argument("query", nargs="*")
    args = parser.parse_args()

    cfg = config.load()
    if args.cmd == "config":
        current = Path(cfg["music_dir"]) if "music_dir" in cfg else None
        if current:
            print(f"Cartella attuale: {current}")
        path = ask_music_dir(current)
        cfg["music_dir"] = str(path)
        config.save(cfg)
        print(f"Salvato. Trovati {count_audio(path)} file audio in {path}")
    elif args.cmd == "scan":
        if "music_dir" not in cfg:
            print("Nessuna cartella impostata: esegui prima 'pld config'.")
            return
        added, updated, removed = scan(Path(cfg["music_dir"]))
        print(f"Aggiunti {added}, aggiornati {updated}, rimossi {removed}.")
    elif args.cmd == "search":
        results = search(" ".join(args.query))
        for t in results:
            print(f"{t.artist} — {t.album} — {t.track:02d} {t.title}")
        print(f"{len(results)} risultati")
    elif args.cmd == "play":
        tracks = search(" ".join(args.query), limit=500)
        if not tracks:
            print("Nessun risultato.")
            return
        asyncio.run(play_cli(tracks))
    elif args.cmd == "settings":
        from .settings import load_settings, settings_path

        load_settings()  # lo crea se non esiste
        print(settings_path())
    else:
        from .tui import PldApp

        PldApp().run()
