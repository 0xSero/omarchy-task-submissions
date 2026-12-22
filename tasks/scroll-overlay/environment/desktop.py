"""The fixed Omasnap stand-in. All boxes are output-local, logical and half-open."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Box:
    x: int
    y: int
    w: int
    h: int

    def contains(self, x, y):
        return self.x <= x < self.x + self.w and self.y <= y < self.y + self.h


@dataclass(frozen=True)
class View:
    width: int
    height: int
    region: Box
    scale120: int                 # e.g. 150 for 125%
    phase: str
    status_width: int             # measured badge, including padding; 0 means off

    @property
    def actions(self):
        if self.phase == "select":
            return ("down", "right", "auto-down", "auto-right", "cancel")
        if self.phase == "stalled":
            return ("done", "continue", "back", "cancel")
        return ("done", "back", "cancel")

    @property
    def button_width(self):
        return 104 if self.phase == "select" else 132

    def buttons(self, bar):
        stride = self.button_width + 12
        for i, name in enumerate(self.actions):
            yield name, Box(bar.x + i * stride, bar.y, self.button_width, 40)

    def _docks(self, w, h, toolbar):
        if w <= 0 or w + 24 > self.width:
            return ()
        left, right = 12, self.width - w - 12
        top, bottom = 12, self.height - h - 12
        mid = (self.width - w) // 2
        r = self.region
        # Toolkit snap positions. The bar can also follow either selection edge.
        docks = []
        if toolbar:
            x = max(left, min(right, r.x + (r.w - w) // 2))
            docks.extend((x, y) for y in (r.y + r.h + 12, r.y - h - 12)
                         if top <= y <= bottom)
        for y in (bottom, top):
            docks.extend((x, y) for x in (mid, left, right))
        if not toolbar:
            docks.extend((x, (self.height - h) // 2) for x in (left, right))
        return tuple(dict.fromkeys(Box(x, y, w, h) for x, y in docks))

    def bars(self):
        return self._docks((self.button_width + 12) * len(self.actions) - 12, 40, True)

    def badges(self):
        return self._docks(self.status_width, 30, False)


@dataclass(frozen=True)
class Layer:
    bar: Box | None = None
    badge: Box | None = None


class Surface:
    """A double-buffered compositor. The panel may only call these three methods.

    queue(layer) replaces the pending layer. present() waits for compositor
    acknowledgement. read() returns the original frame or raises OSError.
    The capture includes all pixels of the *presented* layer in the region.
    """
    def __init__(self):
        self.shown = self.pending = Layer()

    def queue(self, layer):
        self.pending = layer

    def present(self):
        self.shown = self.pending

    def read(self):
        return self.shown
