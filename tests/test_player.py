"""Player against the fake mpv (no audio, no real mpv needed)."""

import asyncio
import sys
from pathlib import Path

import pytest

from pld.player import Player

FAKE_MPV = str(Path(__file__).with_name("fake_mpv.py"))
A, B, C, D = "/m/a.mp3", "/m/b.mp3", "/m/c.mp3", "/m/d.mp3"


async def until(condition, what: str, timeout: float = 5.0) -> None:
    for _ in range(int(timeout / 0.05)):
        if condition():
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"timed out waiting for: {what}")


def run(scenario) -> None:
    """Start a Player on the fake mpv, run scenario(player), always close it."""

    async def main() -> None:
        player = Player(mpv_command=[sys.executable, FAKE_MPV])
        await player.start()
        try:
            await scenario(player)
        finally:
            await player.close()

    asyncio.run(asyncio.wait_for(main(), timeout=30))


def test_move_reorders():
    async def scenario(player):
        for path in (A, B, C, D):
            await player.enqueue(path)
        await player.move(3, 1)
        assert await player.playlist_paths() == [A, D, B, C]

    run(scenario)


def test_set_repeat():
    async def scenario(player):
        assert player.repeat == "off"
        await player.set_repeat("one")
        assert player.repeat == "one"
        assert await player.command("get_property", "loop-file") == "inf"
        assert await player.command("get_property", "loop-playlist") == "no"
        await player.set_repeat("all")
        assert await player.command("get_property", "loop-file") == "no"
        assert await player.command("get_property", "loop-playlist") == "inf"

    run(scenario)


def test_restore_paused_at_index():
    async def scenario(player):
        await player.restore([A, B, C], 1, 0.0, 60.0)
        await until(lambda: player.index == 1 and player.path == B, "song 2 current")
        assert player.paused
        await until(lambda: player.volume == 60.0, "volume 60")
        assert await player.playlist_paths() == [A, B, C]

    run(scenario)


def test_restore_seeks_once():
    async def scenario(player):
        await player.restore([A, B], 1, 42.0, 100.0)
        log = await player.command("get_property", "fake-log")
        seeks = [cmd for cmd in log if cmd[0] == "seek"]
        assert seeks == [["seek", 42.0, "absolute"]]
        loads = [cmd for cmd in log if cmd[0] == "loadfile"]
        assert all(not any("start=" in str(arg) for arg in cmd) for cmd in loads)

    run(scenario)


def test_restore_without_current():
    async def scenario(player):
        await player.restore([A, B], None, 0.0, 100.0)
        assert await player.playlist_paths() == [A, B]
        await asyncio.sleep(0.2)
        assert player.index is None

    run(scenario)


def test_nan_is_refused_not_sent():
    async def scenario(player):
        with pytest.raises(RuntimeError):
            await asyncio.wait_for(player.command("set_property", "volume", float("nan")), 2)
        await player.set_repeat("all")  # the link still works afterwards

    run(scenario)


def test_seek_to_is_absolute():
    async def scenario(player):
        await player.seek_to(12.5)
        log = await player.command("get_property", "fake-log")
        assert ["seek", 12.5, "absolute"] in log

    run(scenario)


def test_restore_without_current_does_not_leave_pause_on():
    async def scenario(player):
        await player.restore([A], None, 0.0, 100.0)
        await player.play_index(0)
        await until(lambda: player.index == 0, "song started")
        await asyncio.sleep(0.1)
        assert not player.paused

    run(scenario)
