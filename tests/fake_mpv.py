"""A tiny fake mpv for the IPC test.

It understands just enough of mpv's JSON IPC (observe_property, loadfile, cycle pause,
add volume, stop...) and listens where --input-ipc-server says: a Unix socket on
Linux/macOS, a named pipe on Windows.
"""

import asyncio
import json
import os
import sys

state = {"playlist": [], "pos": -1, "pause": False, "volume": 100.0, "observed": {}}
sessions: list["Session"] = []


class Session(asyncio.Protocol):
    def connection_made(self, transport) -> None:
        self.transport = transport
        self.buffer = b""
        sessions.append(self)

    def data_received(self, data: bytes) -> None:
        self.buffer += data
        while b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            if line.strip():
                self.handle(json.loads(line))

    def send(self, message: dict) -> None:
        self.transport.write(json.dumps(message).encode() + b"\n")

    def emit(self, name: str, data=None) -> None:
        """Send a property-change event to the client that observes `name`."""
        if name not in state["observed"]:
            return
        event = {"event": "property-change", "id": state["observed"][name], "name": name}
        if data is not None:  # mpv omits "data" when the property is unavailable
            event["data"] = data
        self.send(event)

    def start_playing(self, index: int) -> None:
        state["pos"] = index
        self.emit("path", state["playlist"][index])
        self.emit("playlist-pos", index)
        self.emit("duration", 180.0)
        self.emit("pause", state["pause"])

    def handle(self, request: dict) -> None:
        command = request["command"]
        name = command[0]
        reply = {"error": "success", "data": None, "request_id": request.get("request_id")}

        if name == "observe_property":
            state["observed"][command[2]] = command[1]
        elif name == "loadfile":
            state["playlist"].append(command[1])
            flag = command[2] if len(command) > 2 else "replace"
            if flag == "append-play" and state["pos"] == -1:
                self.send(reply)
                self.start_playing(len(state["playlist"]) - 1)
                return
        elif name == "cycle" and command[1] == "pause":
            state["pause"] = not state["pause"]
            self.send(reply)
            self.emit("pause", state["pause"])
            return
        elif name == "add" and command[1] == "volume":
            state["volume"] += command[2]
            self.send(reply)
            self.emit("volume", state["volume"])
            return
        elif name == "stop":
            state["playlist"].clear()
            state["pos"] = -1
            self.send(reply)
            self.emit("path")  # unavailable now
            self.emit("playlist-pos", -1)
            return
        elif name == "quit":
            self.send(reply)
            os._exit(0)
        self.send(reply)


async def serve(endpoint: str) -> None:
    loop = asyncio.get_running_loop()
    if sys.platform == "win32":
        await loop.start_serving_pipe(Session, endpoint)
    else:
        await loop.create_unix_server(Session, endpoint)
    await asyncio.Event().wait()  # run until the test terminates us


if __name__ == "__main__":
    endpoint = next(a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--input-ipc-server="))
    asyncio.run(serve(endpoint))
