#!/bin/sh
set -eu
cat > /app/panel.py <<'PY'
"""Map one touch sensor to an output rectangle in logical desktop pixels."""
def select(outputs, connector):
    for row in outputs:
        if row["name"] == connector:
            return tuple(row[k] for k in ("x", "y", "width", "height", "transform"))
    return None


def fraction(raw, low, high):
    return min(high, max(low, raw)) - low, high - low


def complement(axis):
    n, d = axis
    return d - n, d


def pixel(axis, size):
    n, d = axis
    return min(size - 1, n * size // d)


def project(output, bounds, x, y):
    ox, oy, w, h, transform = output
    u = fraction(x, *bounds[:2])
    v = fraction(y, *bounds[2:])
    if transform >= 4:
        u = complement(u)
    for _ in range(transform % 4):
        u, v = complement(v), u
    return ox + pixel(u, w), oy + pixel(v, h)
PY
cat > /app/ink.py <<'PY'
"""Keep sensor state even when the overlay has to abandon a stroke."""
from dataclasses import dataclass

from panel import project, select


@dataclass(eq=False)
class Stroke:
    tid: int
    point: tuple | None = None


@dataclass
class Slot:
    tid: int = -1
    x: int | None = None
    y: int | None = None
    stroke: Stroke | None = None

    def identify(self, tid):
        if tid != self.tid:
            self.tid = tid
            # A lift and re-use of the same number still starts a new stroke.
            self.stroke = Stroke(tid) if tid >= 0 else None


class Ink:
    def __init__(self, connector, bounds):
        self.connector = connector
        self.bounds = bounds
        self.output = None
        self.selected = 0
        self.device = {}
        self.drawing = {}

    def cancel(self):
        commands = [("cancel", s, self.drawing[s].tid) for s in sorted(self.drawing)]
        self.drawing.clear()
        for slot in self.device.values():
            slot.stroke = None
        return commands

    def feed(self, event):
        kind, *values = event
        if kind == "layout":
            output = select(values[0], self.connector)
            if output != self.output:
                self.output = output
                return self.cancel()
        elif kind == "resync":
            commands = self.cancel()
            self.selected, snapshot = values
            self.device = {s: Slot(*row) for s, row in snapshot.items()}
            return commands
        elif kind == "slot":
            self.selected = values[0]
        elif kind == "syn":
            return self.flush()
        else:
            slot = self.device.setdefault(self.selected, Slot())
            if kind == "id":
                slot.identify(values[0])
            elif kind == "x":
                slot.x = values[0]
            elif kind == "y":
                slot.y = values[0]
        return []

    def flush(self):
        commands = []
        if self.output is None:
            return commands
        for s, slot in sorted(self.device.items()):
            old = self.drawing.get(s)
            new = slot.stroke
            if old is not None and old is not new:
                commands.append(("up", s, old.tid))
                del self.drawing[s]
            if new is None or slot.x is None or slot.y is None:
                continue
            point = project(self.output, self.bounds, slot.x, slot.y)
            if new.point != point:
                verb = "down" if new.point is None else "move"
                commands.append((verb, s, new.tid, *point))
                new.point = point
                self.drawing[s] = new
        return commands
PY
