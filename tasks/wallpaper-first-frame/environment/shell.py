from dataclasses import dataclass, field

from player import Player


@dataclass
class Output:
    connection: int
    display: object
    still: bytes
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
        blend = bytes((a + b) // 2 for a, b in zip(out.still, pixels))
        out.display.cover(blend)
        out.display.cover(pixels)
        out.display.flip(None)
        out.still = pixels

    def play(self, port, job):
        out = self.outputs[port]
        out.player.start(job)
        out.display.release()

    def notify(self, port, event, connection, job, *data):
        out = self.outputs.get(port)
        if out is None:
            return
        frame = out.player.notify(event, job, *data)
        if frame is not None:
            out.display.flip(frame)
            self.writable(port)

    def writable(self, port):
        out = self.outputs[port]
        if out.player.ready:
            out.display.release()
