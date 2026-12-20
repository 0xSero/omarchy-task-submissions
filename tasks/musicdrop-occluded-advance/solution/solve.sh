#!/bin/bash
set -eu
cat > /app/app.py <<'PY'
from framework import FakeMpv, Store
from queue import Queue


class MusicDropApp:
    def __init__(self, paths, player=None, store=None, repeat="off"):
        self.queue = Queue(paths)
        self.queue.repeat = repeat
        self.player = player if player is not None else FakeMpv()
        self.store = store if store is not None else Store()
        self.current = None
        self.position = 0.0
        self.playing = False
        self.last_save = 0.0

    def start_track(self, path, pos=0.0):
        self.player.load(path, pos)
        self.current = path
        self.position = max(0.0, float(pos))
        self.playing = True

    def _handle_event(self, event):
        kind, path = event
        if kind != "end-file" or not self.playing or path != self.current:
            return
        result, next_path = self.queue.advance_auto()
        if result == "stop":
            self.playing = False
            self.position = 0.0
            return
        self.start_track(next_path, 0.0)

    def _background_tick(self, ctx):
        while True:
            event = self.player.poll()
            if event is None:
                break
            self._handle_event(event)
        if ctx.now - self.last_save >= 5.0:
            self.store.save({"current": self.current, "position": self.position})
            self.last_save = ctx.now

    def _draw(self, ctx):
        ctx.painted = True

    def logic(self, ctx):
        self._background_tick(ctx)

    def ui(self, ctx):
        self._draw(ctx)
PY
