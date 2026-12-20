"""Small deterministic model of the eframe callback loop used by MusicDrop."""


class FrameContext:
    def __init__(self, now):
        self.now = float(now)
        self.painted = False


class FakeMpv:
    def __init__(self, events=()):
        self.events = list(events)
        self.loads = []

    def queue(self, *events):
        self.events.extend(events)

    def poll(self):
        return self.events.pop(0) if self.events else None

    def load(self, path, pos=0.0):
        self.loads.append((path, float(pos)))


class Store:
    def __init__(self):
        self.saves = []

    def save(self, snapshot):
        self.saves.append(dict(snapshot))


class Runtime:
    @staticmethod
    def step(app, visible=True, now=0.0):
        """Run one event-loop turn.

        eframe invokes the optional logic callback on every turn. The UI
        callback only runs when the window is actually painted.
        """
        ctx = FrameContext(now)
        logic = getattr(app, "logic", None)
        if logic is not None:
            logic(ctx)
        if visible:
            app.ui(ctx)
        return ctx
