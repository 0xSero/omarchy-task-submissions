#!/bin/bash
set -eu
cd /app
cat > shell.py <<'PY'
from dataclasses import dataclass, field

from player import Player


@dataclass
class Output:
    connection: int
    display: object
    still: bytes | None
    player: Player = field(default_factory=Player)


class Desktop:
    def __init__(self):
        self.outputs = {}

    def plug(self, port, connection, display, pixels):
        self.outputs[port] = Output(connection, display, pixels)
        display.cover(pixels)

    def unplug(self, port):
        del self.outputs[port]

    def still(self, port, pixels):
        out = self.outputs[port]
        out.player.stop()
        if out.still is not None:
            blend = bytes((a + b) // 2 for a, b in zip(out.still, pixels))
            out.display.cover(blend)
        out.display.cover(pixels)
        out.display.flip(None)
        out.still = pixels

    def play(self, port, job):
        out = self.outputs[port]
        out.player.start(job)

    def notify(self, port, event, connection, job, *data):
        out = self.outputs.get(port)
        if out is None or out.connection != connection:
            return
        frame = out.player.notify(event, job, *data)
        if frame is not None:
            out.display.flip(frame)
            self.writable(port)

    def writable(self, port):
        out = self.outputs[port]
        if out.still is not None and out.player.ready and out.display.release():
            out.still = None
PY
cat > player.py <<'PY'
class Player:
    def __init__(self):
        self.waiting = {}
        self.stop()

    def stop(self):
        self.job = None
        self.last = None
        self.waiting.clear()

    def start(self, job):
        self.stop()
        self.job = job

    @property
    def ready(self):
        return self.last is not None

    def notify(self, event, job, *data):
        if job != self.job:
            return
        if event == "error" or (event == "timeout" and not self.ready):
            self.stop()
        elif event == "decoded":
            serial, pixels = data
            if not self.ready or serial > self.last:
                self.waiting[serial] = bytes(pixels)
        elif event == "presented":
            serial, = data
            frame = self.waiting.pop(serial, None)
            if frame is None:
                return
            self.last = serial
            if self.waiting:
                self.waiting = {n: buf for n, buf in self.waiting.items() if n > serial}
            return frame
PY
