"""Small compositor backend. The renderer owns pixel conversion and buffer pins."""
from dataclasses import dataclass
from math import floor


@dataclass(frozen=True)
class Output:
    name: str
    scale: float
    size: tuple[int, int]  # logical


@dataclass(frozen=True)
class Request:
    client: str
    output: Output
    region: tuple[int, int, int, int] | None
    cursor: bool

    def pixels(self):
        if self.region is None:
            return None
        return tuple(floor(v * self.output.scale + 0.5) for v in self.region)


class Renderer:
    def __init__(self):
        self.allocations = 0
        self.live = {}       # session -> (client, output, physical box, cursor)
        self.pending = {}    # frame -> session
        self.copying = set()
        self.events = []

    def open(self, request):
        self.allocations += 1
        sid = self.allocations
        self.live[sid] = (request.client, request.output, request.pixels(), request.cursor)
        self.copying.add(sid)
        self.events.append(("open", sid))
        return sid

    def submit(self, sid, frame):
        assert sid in self.copying and frame not in self.pending
        self.pending[frame] = sid
        self.events.append(("submit", sid, frame))

    def complete(self, frame):
        sid = self.pending.pop(frame)
        self.events.append(("complete", sid, frame))
        return sid

    def stop(self, sid):
        self.copying.remove(sid)
        self.events.append(("stop", sid))

    def free(self, sid):
        assert sid not in self.copying and sid not in self.pending.values()
        del self.live[sid]
        self.events.append(("free", sid))
