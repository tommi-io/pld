"""The whole app on the fake mpv: shuffle, repeat and session resume."""

import asyncio
import sys
from pathlib import Path

import pytest

from pld import session, tui
from pld.library import Track
from pld.session import Session
from pld.tui import PldApp

FAKE_MPV = [sys.executable, str(Path(__file__).with_name("fake_mpv.py"))]


async def until(condition, what: str, timeout: float = 5.0) -> None:
    for _ in range(int(timeout / 0.05)):
        if condition():
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"timed out waiting for: {what}")


@pytest.fixture
def tracks(tmp_path):
    """Eight songs whose files exist (the session drops missing ones)."""
    result = []
    for i in range(8):
        path = tmp_path / f"{i}.mp3"
        path.write_bytes(b"")
        result.append(Track(str(path), f"Artist {i}", "Album", i + 1, f"Song {i}"))
    return result


@pytest.fixture(autouse=True)
def no_session():
    session.session_path().unlink(missing_ok=True)
    yield
    session.session_path().unlink(missing_ok=True)


def run_app(scenario, mpv_command=FAKE_MPV) -> PldApp:
    app = PldApp(mpv_command=mpv_command)

    async def main() -> None:
        async with app.run_test() as pilot:
            await scenario(app, pilot)

    asyncio.run(asyncio.wait_for(main(), timeout=30))
    return app


def test_resume_restores_queue_paused(tracks):
    session.save(Session(tracks[:3], 1, 0.0, "all", 80.0))

    async def scenario(app, pilot):
        await until(lambda: app.player.index == 1, "song 2 current")
        assert app.queue == tracks[:3]
        assert app.player.paused
        assert app.player.repeat == "all"
        await until(lambda: app.player.volume == 80.0, "volume 80")

    run_app(scenario)


def test_resume_off_ignores_session(tracks, monkeypatch):
    monkeypatch.setattr(tui.S.playback, "resume", False)
    session.save(Session(tracks[:3], 1, 0.0, "off", 100.0))

    async def scenario(app, pilot):
        await asyncio.sleep(0.3)
        assert app.queue == []
        assert app.player.index is None

    run_app(scenario)


def test_failed_start_keeps_session(tracks):
    saved = Session(tracks[:3], 1, 12.0, "one", 50.0)
    session.save(saved)

    async def scenario(app, pilot):
        await pilot.pause()

    run_app(scenario, mpv_command=[sys.executable, "-c", "raise SystemExit(1)"])
    assert session.load() == saved


def test_shuffle_keeps_mirror_aligned(tracks):
    async def scenario(app, pilot):
        await app.enqueue(tracks, notify=False)
        await app.player.play_index(2)
        await until(lambda: app.player.index == 2, "song 3 playing")
        await pilot.press("s")
        await pilot.press("s")
        await app.workers.wait_for_complete()
        assert [t.path for t in app.queue] == await app.player.playlist_paths()
        assert app.queue[:3] == tracks[:3]
        assert sorted(app.queue) == sorted(tracks)
        assert app.player.index == 2

    run_app(scenario)


def test_repeat_cycles():
    async def scenario(app, pilot):
        seen = []
        for _ in range(3):
            await pilot.press("r")
            await pilot.pause()
            seen.append(app.player.repeat)
        assert seen == ["all", "one", "off"]

    run_app(scenario)


def test_quit_saves_session(tracks):
    async def scenario(app, pilot):
        await app.enqueue(tracks[:2], notify=False)
        await until(lambda: app.player.index == 0, "first song playing")
        await pilot.press("q")

    run_app(scenario)
    saved = session.load()
    assert saved is not None and saved.tracks == tracks[:2] and saved.index == 0


def test_double_shuffle_on_long_queue_stays_aligned(tmp_path):
    many = []
    for i in range(300):
        path = tmp_path / f"long{i}.mp3"
        path.write_bytes(b"")
        many.append(Track(str(path), "A", "Al", i, f"Long {i}"))

    async def scenario(app, pilot):
        await app.enqueue(many, notify=False)
        await until(lambda: app.player.index == 0, "first song playing")
        # two presses queued back to back, as a quick double tap does
        app.call_later(app.run_action, "shuffle")
        await asyncio.sleep(0.03)  # the first shuffle is half-way through its moves
        app.call_later(app.run_action, "shuffle")
        await pilot.pause(0.5)
        await app.workers.wait_for_complete()
        await pilot.pause()
        assert [t.path for t in app.queue] == await app.player.playlist_paths()

    run_app(scenario)


def test_failed_restore_leaves_queue_empty(tracks, tmp_path):
    broken = tmp_path / "x.broken"
    broken.write_bytes(b"")
    bad = Track(str(broken), "A", "Al", 9, "Broken")
    session.save(Session([tracks[0], bad, tracks[1]], 0, 0.0, "off", 100.0))

    async def scenario(app, pilot):
        await pilot.pause(0.3)
        assert app.queue == []
        assert await app.player.playlist_paths() == []

    run_app(scenario)


def test_now_playing_refresh_after_bar_is_gone():
    """During shutdown the timer can fire once the widgets are already removed."""
    from pld.widgets import NowPlaying

    async def scenario(app, pilot):
        await app.query_one(NowPlaying).remove()
        await app.query_one("#queue").remove()
        app.refresh_now_playing()  # must not raise
        app._shown_index = -1  # as if the song changed: player_changed redraws the queue
        app.player_changed()

    run_app(scenario)
