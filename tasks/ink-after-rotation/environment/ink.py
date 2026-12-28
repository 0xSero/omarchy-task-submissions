"""Frame adapter for a presentation overlay. Each instance follows one USB panel."""
from panel import select, project


class Ink:
    def __init__(self, connector, bounds):
        self.connector = connector
        self.bounds = bounds
        self.output = None
        self.selected = 0
        self.device = {}
        self.drawing = {}

    def feed(self, event):
        kind, *values = event
        if kind == "layout":
            self.output = select(values[0], self.connector)
        elif kind == "resync":
            self.selected, snapshot = values
            self.device = {s: list(row) for s, row in snapshot.items()}
        elif kind == "slot":
            self.selected = values[0]
        elif kind == "id":
            self.device[self.selected] = [values[0], None, None]
        elif kind in ("x", "y"):
            row = self.device.setdefault(self.selected, [-1, None, None])
            row[1 if kind == "x" else 2] = values[0]
        elif kind == "syn":
            return self.flush()
        return []

    def flush(self):
        commands = []
        for s in sorted(self.device):
            tid, x, y = self.device[s]
            old = self.drawing.get(s)
            if old and old[0] != tid:
                commands.append(("up", s, old[0]))
                del self.drawing[s]
                old = None
            if self.output and tid >= 0 and x is not None and y is not None:
                point = project(self.output, self.bounds, x, y)
                if old != (tid, point):
                    verb = "move" if old else "down"
                    commands.append((verb, s, tid, *point))
                    self.drawing[s] = (tid, point)
        return commands
