"""Smoke test for the mpv link: starts a fake mpv and drives it through Player.

Run it with:  uv run python tests/ipc_smoke.py
On Linux this uses a Unix socket, on Windows a named pipe: the CI runs it on both.
"""

import asyncio
import sys
from pathlib import Path

from pld.player import Player

FAKE_MPV = Path(__file__).with_name("fake_mpv.py")


async def until(condition, what: str, timeout: float = 5.0) -> None:
    for _ in range(int(timeout / 0.05)):
        if condition():
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"timed out waiting for: {what}")


async def main() -> None:
    player = Player(mpv_command=[sys.executable, str(FAKE_MPV)])
    await player.start()
    print("connected through", player._endpoint)

    await player.enqueue("/music/a.mp3")
    await until(lambda: player.path == "/music/a.mp3", "the path of the first song")
    # path and playlist-pos arrive as separate events: wait for both, do not assume an order
    await until(lambda: player.index == 0, "the playlist position of the first song")
    await until(lambda: player.duration == 180.0, "the duration")

    await player.enqueue("/music/b.mp3")  # appended: it must not change what is playing
    await asyncio.sleep(0.2)
    assert player.path == "/music/a.mp3"

    await player.toggle_pause()
    await until(lambda: player.paused, "pause")
    await player.toggle_pause()
    await until(lambda: not player.paused, "resume")

    await player.add_volume(5)
    await until(lambda: player.volume == 105.0, "volume +5")

    await player.clear()
    await until(lambda: player.path is None and player.index is None, "the queue being cleared")

    await player.close()
    assert player._proc.returncode is not None, "mpv should have exited"
    if sys.platform != "win32":
        assert not Path(player._endpoint).exists(), "the socket should be removed"
    print("IPC smoke test: OK")


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(main(), timeout=30))
