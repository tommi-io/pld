import asyncio
import json
import shutil
import sys
from collections.abc import Callable
from pathlib import Path

from .paths import mpv_endpoint

OBSERVED = ("time-pos", "duration", "pause", "path", "playlist-pos", "volume")


async def _connect(endpoint: str) -> tuple[asyncio.StreamReader, asyncio.StreamWriter]:
    """Open mpv's IPC: a named pipe on Windows, a Unix socket elsewhere."""
    if sys.platform != "win32":
        return await asyncio.open_unix_connection(endpoint)
    # asyncio has no open_pipe_connection: build the streams by hand (Proactor loop only)
    loop = asyncio.get_running_loop()
    reader = asyncio.StreamReader(limit=2**20)
    protocol = asyncio.StreamReaderProtocol(reader)
    transport, _ = await loop.create_pipe_connection(lambda: protocol, endpoint)
    return reader, asyncio.StreamWriter(transport, protocol, reader, loop)


class Player:
    def __init__(
        self,
        on_change: Callable[[], None] | None = None,
        mpv_command: list[str] | None = None,
    ) -> None:
        self.on_change = on_change  # called on every state change
        self.on_seeked: Callable[[float], None] | None = None  # called with the position after a seek
        self._seeking = False
        self.path: str | None = None
        self.position = 0.0
        self.duration = 0.0
        self.paused = False
        self.index: int | None = None  # position in mpv's playlist
        self.volume = 100.0
        self.repeat = "off"  # "off", "all" (the whole queue) or "one" (the current song)
        self._mpv_command = mpv_command  # None: the real mpv; the tests pass a fake one
        self._endpoint = mpv_endpoint()
        self._proc: asyncio.subprocess.Process | None = None
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._task: asyncio.Task | None = None
        self._pending: dict[int, asyncio.Future] = {}
        self._next_id = 1

    def _command_line(self) -> list[str]:
        if self._mpv_command is not None:
            return list(self._mpv_command)
        # which() also finds mpv.exe / mpv.com on Windows
        mpv = shutil.which("mpv")
        if mpv is None:
            raise RuntimeError("mpv not found: install it and make sure it is on your PATH")
        return [mpv]

    async def start(self) -> None:
        if sys.platform != "win32":
            Path(self._endpoint).unlink(missing_ok=True)  # left over by a crash
        try:
            self._proc = await asyncio.create_subprocess_exec(
                *self._command_line(),
                "--idle=yes", "--no-video", "--no-terminal",
                f"--input-ipc-server={self._endpoint}",
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
        except FileNotFoundError:
            raise RuntimeError("mpv not found: install it and make sure it is on your PATH") from None

        # the socket / pipe appears when mpv is ready: retry for a few seconds
        for _ in range(50):
            if self._proc.returncode is not None:
                raise RuntimeError(f"mpv exited at startup (code {self._proc.returncode})")
            try:
                self._reader, self._writer = await _connect(self._endpoint)
                break
            except OSError:  # not there yet (Unix: missing / refused; Windows: missing / busy)
                await asyncio.sleep(0.1)
        else:
            raise RuntimeError("mpv is not responding")

        self._task = asyncio.create_task(self._read_loop())
        for i, name in enumerate(OBSERVED, start=1):
            await self.command("observe_property", i, name)

    async def _read_loop(self) -> None:
        assert self._reader is not None
        try:
            while line := await self._reader.readline():
                try:
                    msg = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if "request_id" in msg:  # reply to one of our commands
                    fut = self._pending.pop(msg["request_id"], None)
                    if fut and not fut.done():
                        fut.set_result(msg)
                elif msg.get("event") == "property-change":
                    self._on_property(msg["name"], msg.get("data"))
                elif msg.get("event") == "seek":
                    self._seeking = True
                elif msg.get("event") == "playback-restart" and self._seeking:
                    # the seek is done (playback-restart also comes when a song starts)
                    self._seeking = False
                    if self.on_seeked:
                        asyncio.get_running_loop().create_task(self._report_seek())
        except (OSError, ValueError):
            pass  # the connection broke (on Windows a closed pipe raises instead of returning b"")
        # the connection closed: release whoever was waiting
        for fut in self._pending.values():
            if not fut.done():
                fut.set_exception(RuntimeError("mpv has exited"))
        self._pending.clear()

    async def _report_seek(self) -> None:
        try:
            position = await self.command("get_property", "time-pos")
        except RuntimeError:
            return
        if isinstance(position, (int, float)) and self.on_seeked:
            self.on_seeked(float(position))

    def _on_property(self, name: str, value) -> None:
        if name == "time-pos":
            self.position = value or 0.0
            return  # changes too many times per second: the TUI uses a timer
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
        if self._task is not None and self._task.done():
            raise RuntimeError("mpv has exited")
        request_id = self._next_id
        self._next_id += 1
        try:
            # strict JSON: mpv cannot parse NaN / Infinity and would never answer
            line = json.dumps({"command": list(args), "request_id": request_id}, allow_nan=False)
        except ValueError:
            raise RuntimeError(f"mpv: invalid value in {args[0]}") from None
        fut = asyncio.get_running_loop().create_future()
        self._pending[request_id] = fut

        try:
            self._writer.write(line.encode() + b"\n")
            await self._writer.drain()
        except OSError:  # broken socket / pipe: callers only expect RuntimeError
            self._pending.pop(request_id, None)
            raise RuntimeError("mpv has exited") from None

        reply = await fut
        if reply.get("error") != "success":
            raise RuntimeError(f"mpv: {reply.get('error')}")
        return reply.get("data")

    # --- high-level operations ---
    async def play(self, paths: list[str]) -> None:
        for i, path in enumerate(paths):
            await self.command("loadfile", path, "replace" if i == 0 else "append")
        await self.command("set_property", "pause", False)

    async def set_pause(self, paused: bool) -> None:
        await self.command("set_property", "pause", paused)

    async def toggle_pause(self) -> None:
        await self.command("cycle", "pause")

    async def seek(self, seconds: float) -> None:
        await self.command("seek", seconds, "relative")

    async def seek_to(self, seconds: float) -> None:
        await self.command("seek", seconds, "absolute")

    async def next(self) -> None:
        await self.command("playlist-next")

    async def prev(self) -> None:
        await self.command("playlist-prev")

    async def set_volume(self, volume: int) -> None:
        await self.command("set_property", "volume", volume)

    async def enqueue(self, path: str) -> None:
        # append-play: add to the queue, and if nothing is playing start from this song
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
        if sys.platform != "win32":  # a named pipe goes away with mpv
            Path(self._endpoint).unlink(missing_ok=True)

    async def play_next(self, path: str) -> None:
        # insert-next: right after the current song
        await self.command("loadfile", path, "insert-next")

    async def move(self, src: int, dst: int) -> None:
        # the entry at src takes dst's place (it lands exactly at dst when src > dst)
        await self.command("playlist-move", src, dst)

    async def set_repeat(self, mode: str) -> None:
        await self.command("set_property", "loop-playlist", "inf" if mode == "all" else "no")
        await self.command("set_property", "loop-file", "inf" if mode == "one" else "no")
        self.repeat = mode

    async def playlist_paths(self) -> list[str]:
        return [entry["filename"] for entry in await self.command("get_property", "playlist")]

    async def restore(
        self, paths: list[str], index: int | None, position: float, volume: float
    ) -> None:
        """Load a saved queue paused, with paths[index] current at position seconds."""
        await self.command("set_property", "pause", True)
        await self.command("set_property", "volume", volume)
        for path in paths:
            await self.command("loadfile", path, "append")
        if index is None:
            # no song to hold paused: the next one the user starts must play
            await self.command("set_property", "pause", False)
            return
        await self.command("playlist-play-index", index)
        if position <= 0:
            return
        # seek once the file is loaded. Not a per-file start= option: it would stay on the
        # entry, and with repeat the song would start from there again on every loop.
        for _ in range(100):
            if self.index == index and self.duration > 0:
                await self.command("seek", position, "absolute")
                return
            await asyncio.sleep(0.05)

    async def clear(self) -> None:
        # stop: stop playback and empty mpv's playlist
        await self.command("stop")
