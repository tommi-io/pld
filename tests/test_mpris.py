"""MPRIS on a private D-Bus session bus: the tests never show up on the desktop's bus."""

import asyncio
import inspect
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

if not sys.platform.startswith("linux") or shutil.which("dbus-daemon") is None:
    pytest.skip("MPRIS needs Linux and dbus-daemon", allow_module_level=True)

from dbus_fast import Message, MessageType, Variant  # noqa: E402
from dbus_fast.aio import MessageBus  # noqa: E402

from pld import session, tui  # noqa: E402
from pld.library import Track  # noqa: E402
from pld.tui import PldApp  # noqa: E402

FAKE_MPV = [sys.executable, str(Path(__file__).with_name("fake_mpv.py"))]
NAME = "org.mpris.MediaPlayer2.pld"
PATH = "/org/mpris/MediaPlayer2"
ROOT = "org.mpris.MediaPlayer2"
PLAYER = "org.mpris.MediaPlayer2.Player"


@pytest.fixture(autouse=True)
def private_bus(monkeypatch):
    # conftest turns media keys off for every other test: on here, on a bus of our own
    monkeypatch.setattr(tui.S.playback, "media_keys", True)
    daemon = subprocess.Popen(
        ["dbus-daemon", "--session", "--nofork", "--print-address"],
        stdout=subprocess.PIPE, text=True,
    )
    address = daemon.stdout.readline().strip()
    daemon.stdout.close()
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", address)
    yield address
    daemon.terminate()
    daemon.wait()


@pytest.fixture(autouse=True)
def no_session():
    session.session_path().unlink(missing_ok=True)
    yield
    session.session_path().unlink(missing_ok=True)


@pytest.fixture
def tracks():
    return [Track(f"/m/{i}.mp3", f"Artist {i}", f"Album {i}", i + 1, f"Song {i}") for i in range(3)]


async def until(condition, what: str, timeout: float = 5.0) -> None:
    for _ in range(int(timeout / 0.05)):
        if await condition() if inspect.iscoroutinefunction(condition) else condition():
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"timed out waiting for: {what}")


async def get(bus, interface: str, prop: str, name: str = NAME):
    reply = await bus.call(Message(
        destination=name, path=PATH, interface="org.freedesktop.DBus.Properties",
        member="Get", signature="ss", body=[interface, prop],
    ))
    assert reply.message_type == MessageType.METHOD_RETURN, reply.body
    return reply.body[0].value


async def put(bus, interface: str, prop: str, value: Variant) -> None:
    reply = await bus.call(Message(
        destination=NAME, path=PATH, interface="org.freedesktop.DBus.Properties",
        member="Set", signature="ssv", body=[interface, prop, value],
    ))
    assert reply.message_type == MessageType.METHOD_RETURN, reply.body


async def call(bus, member: str, signature: str = "", body: list | None = None) -> None:
    reply = await bus.call(Message(
        destination=NAME, path=PATH, interface=PLAYER, member=member,
        signature=signature, body=body or [],
    ))
    assert reply.message_type == MessageType.METHOD_RETURN, reply.body


async def names(bus) -> list[str]:
    reply = await bus.call(Message(
        destination="org.freedesktop.DBus", path="/org/freedesktop/DBus",
        interface="org.freedesktop.DBus", member="ListNames",
    ))
    return reply.body[0]


def run_app(scenario) -> None:
    async def main() -> None:
        client = await MessageBus().connect()
        app = PldApp(mpv_command=FAKE_MPV)
        try:
            async with app.run_test() as pilot:
                await scenario(app, pilot, client)
        finally:
            client.disconnect()

    asyncio.run(asyncio.wait_for(main(), timeout=30))


def test_name_and_identity():
    async def scenario(app, pilot, client):
        await until(lambda: app.mpris.name is not None, "MPRIS started")
        assert NAME in await names(client)
        assert await get(client, ROOT, "Identity") == "pld"
        assert await get(client, PLAYER, "PlaybackStatus") == "Stopped"

    run_app(scenario)


def test_metadata_and_status(tracks):
    async def scenario(app, pilot, client):
        await until(lambda: app.mpris.name is not None, "MPRIS started")
        await app.enqueue(tracks, notify=False)
        await until(lambda: app.player.index == 0, "first song playing")

        async def has_title():
            return (await get(client, PLAYER, "Metadata")).get("xesam:title", Variant("s", "")).value == "Song 0"

        await until(has_title, "metadata of song 0")
        meta = await get(client, PLAYER, "Metadata")
        assert meta["xesam:artist"].value == ["Artist 0"]
        assert meta["xesam:album"].value == "Album 0"
        assert meta["mpris:trackid"].value == "/org/pld/track/0"
        assert meta["mpris:length"].value == 180_000_000
        assert await get(client, PLAYER, "PlaybackStatus") == "Playing"

    run_app(scenario)


def test_controls(tracks):
    async def scenario(app, pilot, client):
        await until(lambda: app.mpris.name is not None, "MPRIS started")
        await app.enqueue(tracks, notify=False)
        await until(lambda: app.player.index == 0, "first song playing")

        await call(client, "PlayPause")
        await until(lambda: app.player.paused, "paused")

        async def status_paused():
            return await get(client, PLAYER, "PlaybackStatus") == "Paused"

        await until(status_paused, "PlaybackStatus Paused")

        await call(client, "Next")
        await until(lambda: app.player.index == 1, "next song")

        await put(client, PLAYER, "LoopStatus", Variant("s", "Track"))
        await until(lambda: app.player.repeat == "one", "repeat one")
        assert await get(client, PLAYER, "LoopStatus") == "Track"

        await put(client, PLAYER, "Volume", Variant("d", 0.4))
        await until(lambda: app.player.volume == 40, "volume 40")

        await call(client, "Stop")
        await pilot.pause(0.2)
        assert app.player.paused and len(app.queue) == 3

    run_app(scenario)


def test_set_position_only_for_current_track(tracks):
    async def scenario(app, pilot, client):
        await until(lambda: app.mpris.name is not None, "MPRIS started")
        await app.enqueue(tracks, notify=False)
        await until(lambda: app.player.index == 0, "first song playing")

        await call(client, "SetPosition", "ox", ["/org/pld/track/2", 5_000_000])  # not current
        await call(client, "SetPosition", "ox", ["/org/pld/track/0", 30_000_000])
        await call(client, "Seek", "x", [-10_000_000])
        await pilot.pause(0.3)
        seeks = [c for c in await app.player.command("get_property", "fake-log") if c[0] == "seek"]
        assert seeks == [["seek", 30.0, "absolute"], ["seek", -10.0, "relative"]]

    run_app(scenario)


def test_second_instance_gets_its_own_name():
    async def scenario(app, pilot, client):
        await until(lambda: app.mpris.name is not None, "MPRIS started")
        assert app.mpris.name == f"{NAME}.instance{os.getpid()}"
        assert await get(client, ROOT, "Identity", name=app.mpris.name) == "pld"

    async def main() -> None:
        other = await MessageBus().connect()
        await other.request_name(NAME)  # another pld already running
        try:
            client = await MessageBus().connect()
            app = PldApp(mpv_command=FAKE_MPV)
            async with app.run_test() as pilot:
                await scenario(app, pilot, client)
            client.disconnect()
        finally:
            other.disconnect()

    asyncio.run(asyncio.wait_for(main(), timeout=30))


def test_media_keys_off(monkeypatch):
    monkeypatch.setattr(tui.S.playback, "media_keys", False)

    async def scenario(app, pilot, client):
        await pilot.pause(0.3)
        assert not any(n.startswith(NAME) for n in await names(client))

    run_app(scenario)


def test_commands_work_while_typing_a_search(tracks):
    async def scenario(app, pilot, client):
        await until(lambda: app.mpris.name is not None, "MPRIS started")
        await app.enqueue(tracks, notify=False)
        await until(lambda: app.player.index == 0, "first song playing")
        app.set_focus(app.query_one("#search"))
        await call(client, "PlayPause")
        await until(lambda: app.player.paused, "paused from the media key")
        await call(client, "Next")
        await until(lambda: app.player.index == 1, "next from the media key")

    run_app(scenario)


def test_pause_when_stopped_does_nothing(tracks):
    async def scenario(app, pilot, client):
        await until(lambda: app.mpris.name is not None, "MPRIS started")
        await call(client, "Pause")  # the queue is empty: nothing to pause
        await pilot.pause(0.3)
        await app.enqueue(tracks, notify=False)
        await until(lambda: app.player.index == 0, "first song")
        await pilot.pause(0.2)
        assert not app.player.paused

    run_app(scenario)


def test_seeked_comes_from_mpv(tracks):
    async def scenario(app, pilot, client):
        await until(lambda: app.mpris.name is not None, "MPRIS started")
        seeked = []
        reply = await client.call(Message(
            destination="org.freedesktop.DBus", path="/org/freedesktop/DBus",
            interface="org.freedesktop.DBus", member="AddMatch", signature="s",
            body=[f"type='signal',interface='{PLAYER}',member='Seeked'"],
        ))
        assert reply.message_type == MessageType.METHOD_RETURN
        client.add_message_handler(
            lambda m: seeked.append(m.body[0]) if m.member == "Seeked" else None
        )
        await app.enqueue(tracks, notify=False)
        await until(lambda: app.player.index == 0, "first song")
        await app.run_action(f"seek({tui.SEEK})")  # pld's own key, not a media key
        await until(lambda: seeked, "Seeked after a key seek")
        assert seeked == [tui.SEEK * 1_000_000]

    run_app(scenario)


def test_name_refused_does_not_crash(monkeypatch):
    from dbus_fast.errors import DBusError

    async def refuse(self, name, flags=None):
        raise DBusError("org.freedesktop.DBus.Error.AccessDenied", "not allowed")

    monkeypatch.setattr(MessageBus, "request_name", refuse)

    async def scenario(app, pilot, client):
        await pilot.pause(0.5)
        assert app.is_running and app.mpris.name is None

    run_app(scenario)


def test_silent_bus_does_not_freeze_startup(monkeypatch, tmp_path):
    import socket

    path = str(tmp_path / "silent.sock")
    server = socket.socket(socket.AF_UNIX)
    server.bind(path)
    server.listen()  # accepts connections, never answers
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", f"unix:path={path}")

    async def main() -> None:
        app = PldApp(mpv_command=FAKE_MPV)
        async with app.run_test() as pilot:
            await until(lambda: app.player.index is None and app.is_running, "app up")
            app.call_later(app.run_action, "toggle_help")
            await pilot.pause(0.3)
            assert app.mpris.name is None

    try:
        asyncio.run(asyncio.wait_for(main(), timeout=15))
    finally:
        server.close()


def test_no_session_bus_is_silent(monkeypatch):
    from pld.mpris import Mpris

    monkeypatch.delenv("DBUS_SESSION_BUS_ADDRESS")

    class App:
        player = None
        queue = []

    async def main():
        mpris = Mpris(App())
        assert await mpris.start() is None
        assert mpris.name is None

    asyncio.run(main())
