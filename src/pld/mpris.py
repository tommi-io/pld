"""MPRIS on Linux: media keys, the desktop's media controls and playerctl drive pld.

pld publishes org.mpris.MediaPlayer2.pld on the D-Bus session bus. Commands coming in are
turned into the app's own actions (app.run_action through call_later), so they queue up
with the keys and never run in the middle of one (a shuffle, for example). The state goes
out with PropertiesChanged, only for the values that changed.

dbus-fast is imported only here, and only on Linux: elsewhere pld runs without it.
"""

import asyncio
import os
import sys
from pathlib import Path

from .notify import cover_file

NAME = "org.mpris.MediaPlayer2.pld"
PATH = "/org/mpris/MediaPlayer2"
NO_TRACK = "/org/mpris/MediaPlayer2/TrackList/NoTrack"
CONNECT_TIMEOUT = 3.0  # seconds
MAX_VOLUME = 1.3  # mpv's default volume-max is 130%

LOOP_TO_REPEAT = {"None": "off", "Playlist": "all", "Track": "one"}
REPEAT_TO_LOOP = {mode: loop for loop, mode in LOOP_TO_REPEAT.items()}


def track_id(index: int) -> str:
    return f"/org/pld/track/{index}"


def _file_uri(path: str) -> str | None:
    try:
        return Path(path).resolve().as_uri()
    except ValueError:
        return None


class Mpris:
    def __init__(self, app) -> None:
        self.app = app
        self.name: str | None = None  # the bus name, once published
        self._bus = None
        self._player = None
        self._sent: dict = {}  # last values sent with PropertiesChanged
        self._art: dict[str, str | None] = {}  # song path -> file:// URI of its cover
        self._art_tasks: set[asyncio.Task] = set()

    # --- the app's state, as MPRIS wants it ---
    def current(self):
        """(index, Track) of the current song, or (None, None)."""
        player, queue = self.app.player, self.app.queue
        index = player.index
        if player.path is None or index is None or not 0 <= index < len(queue):
            return None, None
        return index, queue[index]

    def status(self) -> str:
        index, _ = self.current()
        if index is None:
            return "Stopped"
        return "Paused" if self.app.player.paused else "Playing"

    def metadata(self, variant) -> dict:
        index, track = self.current()
        if track is None:
            return {"mpris:trackid": variant("o", NO_TRACK)}
        meta = {
            "mpris:trackid": variant("o", track_id(index)),
            "xesam:title": variant("s", track.title),
            "xesam:artist": variant("as", [track.artist]),
            "xesam:album": variant("s", track.album),
        }
        if self.app.player.duration > 0:
            meta["mpris:length"] = variant("x", int(self.app.player.duration * 1_000_000))
        url = _file_uri(track.path)
        if url:
            meta["xesam:url"] = variant("s", url)
        art = self._art.get(track.path)
        if art:
            meta["mpris:artUrl"] = variant("s", art)
        elif track.path not in self._art:
            self._find_art(track.path)
        return meta

    def _find_art(self, path: str) -> None:
        self._art[path] = None  # looked up once per song
        if len(self._art) > 200:
            self._art.clear()
            self._art[path] = None

        async def find() -> None:
            cover = await asyncio.to_thread(cover_file, path)
            if cover is not None:
                self._art[path] = cover.as_uri()
                self.update()

        task = asyncio.get_running_loop().create_task(find())
        self._art_tasks.add(task)
        task.add_done_callback(self._art_tasks.discard)

    # --- commands from the bus ---
    def run(self, action: str, *args) -> None:
        """Queue one of the app's actions, behind any key being handled.

        The action method is called directly: run_action would apply the app's key filters,
        and a media key must work while you type a search or a dialog is open.
        """
        self.app.call_later(getattr(self.app, f"action_{action}"), *args)

    def run_if_playing(self, action: str) -> None:
        # with nothing current, mpv's pause would stick and the next song would start paused
        if self.status() != "Stopped":
            self.run(action)

    # --- lifetime ---
    async def start(self) -> str | None:
        """Publish pld on the session bus. Returns why it could not, or None."""
        if not sys.platform.startswith("linux"):
            return None  # MPRIS is a Linux thing: nothing to say elsewhere
        if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
            return None  # no desktop session (ssh, a console): nothing to warn about
        try:
            from dbus_fast import NameFlag, RequestNameReply
            from dbus_fast.aio import MessageBus
        except ImportError:
            return "Media keys disabled: the dbus-fast package is missing"

        bus = MessageBus()

        async def publish():
            await bus.connect()
            root, player = _interfaces(self)
            bus.export(PATH, root)
            bus.export(PATH, player)
            name = NAME
            if await bus.request_name(name, NameFlag.DO_NOT_QUEUE) != RequestNameReply.PRIMARY_OWNER:
                # another pld has it: the MPRIS spec's way to tell instances apart
                name = f"{NAME}.instance{os.getpid()}"
                await bus.request_name(name, NameFlag.DO_NOT_QUEUE)
            return player, name

        try:
            # a bus that accepts but never answers must not hold up the app
            player, name = await asyncio.wait_for(publish(), CONNECT_TIMEOUT)
        except Exception as e:  # timeout, refused, name not allowed (sandboxes), dropped...
            bus.disconnect()
            return f"Media keys disabled: D-Bus {type(e).__name__} {e}".rstrip()
        self._bus, self._player, self.name = bus, player, name
        self.update()
        return None

    def update(self) -> None:
        """Tell the bus what changed since last time."""
        if self._player is None:
            return
        from dbus_fast import Variant

        values = {
            "PlaybackStatus": self.status(),
            "LoopStatus": REPEAT_TO_LOOP.get(self.app.player.repeat, "None"),
            "Volume": self.app.player.volume / 100,
            "Metadata": self.metadata(Variant),
        }
        changed = {k: v for k, v in values.items() if self._sent.get(k) != v}
        if changed:
            self._sent.update(changed)
            self._player.emit_properties_changed(changed)

    def seeked(self, seconds: float) -> None:
        if self._player is not None:
            self._player.Seeked(int(seconds * 1_000_000))

    async def close(self) -> None:
        for task in list(self._art_tasks):
            task.cancel()
        if self._bus is not None:
            self._bus.disconnect()
            self._bus = self._player = self.name = None


def _interfaces(mpris: Mpris):
    """The two MPRIS interfaces. Built here so dbus-fast is imported only when used."""
    from dbus_fast import PropertyAccess, Variant
    from dbus_fast.service import ServiceInterface, dbus_property, method, signal

    READ = PropertyAccess.READ
    player = mpris.app.player

    class Root(ServiceInterface):
        def __init__(self) -> None:
            super().__init__("org.mpris.MediaPlayer2")

        @method()
        def Raise(self) -> None:
            pass  # a terminal app cannot raise its window

        @method()
        def Quit(self) -> None:
            mpris.run("quit")

        @dbus_property(access=READ)
        def CanQuit(self) -> "b":
            return True

        @dbus_property(access=READ)
        def CanRaise(self) -> "b":
            return False

        @dbus_property(access=READ)
        def HasTrackList(self) -> "b":
            return False

        @dbus_property(access=READ)
        def Identity(self) -> "s":
            return "pld"

        @dbus_property(access=READ)
        def SupportedUriSchemes(self) -> "as":
            return []

        @dbus_property(access=READ)
        def SupportedMimeTypes(self) -> "as":
            return []

    class Player(ServiceInterface):
        def __init__(self) -> None:
            super().__init__("org.mpris.MediaPlayer2.Player")

        @method()
        def Next(self) -> None:
            mpris.run("skip_next")

        @method()
        def Previous(self) -> None:
            mpris.run("skip_prev")

        @method()
        def PlayPause(self) -> None:
            mpris.run_if_playing("play_pause")

        @method()
        def Play(self) -> None:
            mpris.run_if_playing("resume")

        @method()
        def Pause(self) -> None:
            mpris.run_if_playing("pause")

        @method()
        def Stop(self) -> None:
            mpris.run_if_playing("pause")  # a Stop key must not throw the queue away

        # Seeked is sent when mpv reports the seek done (Player.on_seeked), for every seek
        @method()
        def Seek(self, offset: "x") -> None:
            mpris.run("seek", offset / 1_000_000)

        @method()
        def SetPosition(self, track: "o", position: "x") -> None:
            index, _ = mpris.current()
            if index is None or track != track_id(index) or position < 0:
                return  # the spec: ignore it if the song has changed meanwhile
            mpris.run("seek_to", position / 1_000_000)

        @method()
        def OpenUri(self, uri: "s") -> None:
            pass

        @signal()
        def Seeked(self, position) -> "x":
            return position

        @dbus_property(access=READ)
        def PlaybackStatus(self) -> "s":
            return mpris.status()

        @dbus_property()
        def LoopStatus(self) -> "s":
            return REPEAT_TO_LOOP.get(player.repeat, "None")

        @LoopStatus.setter
        def LoopStatus(self, value: "s") -> None:
            if value in LOOP_TO_REPEAT:
                mpris.run("set_repeat", LOOP_TO_REPEAT[value])

        @dbus_property(access=READ)
        def Rate(self) -> "d":
            return 1.0

        @dbus_property(access=READ)
        def MinimumRate(self) -> "d":
            return 1.0

        @dbus_property(access=READ)
        def MaximumRate(self) -> "d":
            return 1.0

        @dbus_property(access=READ)
        def Metadata(self) -> "a{sv}":
            return mpris.metadata(Variant)

        @dbus_property()
        def Volume(self) -> "d":
            return player.volume / 100

        @Volume.setter
        def Volume(self, value: "d") -> None:
            value = min(max(value, 0.0), MAX_VOLUME)
            mpris.run("set_volume", round(value * 100))

        @dbus_property(access=READ)
        def Position(self) -> "x":
            return int(player.position * 1_000_000)

        @dbus_property(access=READ)
        def CanGoNext(self) -> "b":
            return True

        @dbus_property(access=READ)
        def CanGoPrevious(self) -> "b":
            return True

        @dbus_property(access=READ)
        def CanPlay(self) -> "b":
            return True

        @dbus_property(access=READ)
        def CanPause(self) -> "b":
            return True

        @dbus_property(access=READ)
        def CanSeek(self) -> "b":
            return True

        @dbus_property(access=READ)
        def CanControl(self) -> "b":
            return True

    return Root(), Player()
