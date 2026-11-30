import asyncio
import json
import os
from collections.abc import Callable
from pathlib import Path


def socket_path() -> str:
    runtime = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
    return f"{runtime}/pld-mpv.sock"


class Player:
    def __init__(self, on_change: Callable[[], None] | None = None) -> None:
        self.on_change = on_change  # chiamata a ogni variazione di stato
        self.path: str | None = None
        self.position = 0.0
        self.duration = 0.0
        self.paused = False
        self.index: int | None = None  # posizione nella playlist di mpv
        self.volume = 100.0
        self._proc: asyncio.subprocess.Process | None = None
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._task: asyncio.Task | None = None
        self._pending: dict[int, asyncio.Future] = {}
        self._next_id = 1

    async def start(self) -> None:
        sock = socket_path()
        Path(sock).unlink(missing_ok=True)
        try:
            self._proc = await asyncio.create_subprocess_exec(
                "mpv", "--idle=yes", "--no-video", "--no-terminal",
                f"--input-ipc-server={sock}",
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except FileNotFoundError:
            raise RuntimeError("mpv non trovato: sudo dnf install mpv") from None

        # il socket compare quando mpv è pronto: riprovo per qualche secondo
        for _ in range(50):
            try:
                self._reader, self._writer = await asyncio.open_unix_connection(sock)
                break
            except (FileNotFoundError, ConnectionRefusedError):
                await asyncio.sleep(0.1)
        else:
            raise RuntimeError("mpv non risponde")

        self._task = asyncio.create_task(self._read_loop())
        for i, name in enumerate(("time-pos", "duration", "pause", "path", "playlist-pos", "volume"), start=1):
            await self.command("observe_property", i, name)

    async def _read_loop(self) -> None:
        assert self._reader is not None
        while line := await self._reader.readline():
            msg = json.loads(line)
            if "request_id" in msg:  # risposta a un nostro comando
                fut = self._pending.pop(msg["request_id"], None)
                if fut and not fut.done():
                    fut.set_result(msg)
            elif msg.get("event") == "property-change":
                self._on_property(msg["name"], msg.get("data"))
        # il socket si è chiuso: sblocco chi stava aspettando
        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(RuntimeError("mpv si è chiuso"))

    def _on_property(self, name: str, value) -> None:
        if name == "time-pos":
            self.position = value or 0.0
            return  # cambia troppe volte al secondo: la TUI usa un timer
        if name == "duration":
            self.duration = value or 0.0
        elif name == "pause":
            self.paused = bool(value)
        elif name == "path":
            self.path = value
        elif name == "playlist-pos":
            self.index = value if isinstance(value, int) and value >= 0 else None
        elif name == "volume":
            self.volume = value or 0.0
        if self.on_change:
            self.on_change()

    async def command(self, *args):
        assert self._writer is not None
        request_id = self._next_id
        self._next_id += 1
        fut = asyncio.get_running_loop().create_future()
        self._pending[request_id] = fut

        payload = {"command": list(args), "request_id": request_id}
        self._writer.write(json.dumps(payload).encode() + b"\n")
        await self._writer.drain()

        reply = await fut
        if reply.get("error") != "success":
            raise RuntimeError(f"mpv: {reply.get('error')}")
        return reply.get("data")

    # --- operazioni di alto livello ---
    async def play(self, paths: list[str]) -> None:
        for i, path in enumerate(paths):
            await self.command("loadfile", path, "replace" if i == 0 else "append")
        await self.command("set_property", "pause", False)

    async def toggle_pause(self) -> None:
        await self.command("cycle", "pause")

    async def seek(self, seconds: float) -> None:
        await self.command("seek", seconds, "relative")

    async def next(self) -> None:
        await self.command("playlist-next")

    async def prev(self) -> None:
        await self.command("playlist-prev")

    async def set_volume(self, volume: int) -> None:
        await self.command("set_property", "volume", volume)

    async def enqueue(self, path: str) -> None:
        # append-play: accoda, e se non suona niente parte da questo brano
        await self.command("loadfile", path, "append-play")

    async def play_index(self, index: int) -> None:
        await self.command("playlist-play-index", index)

    async def remove(self, index: int) -> None:
        await self.command("playlist-remove", index)

    async def add_volume(self, delta: int) -> None:
        await self.command("add", "volume", delta)

    async def close(self) -> None:
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
            await self._proc.wait()
        if self._task:
            self._task.cancel()
        if self._writer:
            self._writer.close()
        Path(socket_path()).unlink(missing_ok=True)

    async def play_next(self, path: str) -> None:
        # insert-next: subito dopo il brano in corso
        await self.command("loadfile", path, "insert-next")

    async def clear(self) -> None:
        # stop: ferma la riproduzione e svuota la playlist di mpv
        await self.command("stop")
