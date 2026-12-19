#!/bin/bash
set -eu
cat > /app/manager.py <<'PY'
from collections import Counter

from renderer import Renderer, Request


class Manager:
    def __init__(self, renderer: Renderer):
        self.gpu = renderer
        self.active = {}
        self.draining = set()
        self.pins = Counter()

    def capture(self, request: Request, frame):
        key = (request.client, request.output, request.pixels(), request.cursor)
        if key not in self.active:
            self.active[key] = self.gpu.open(request)
        sid = self.active[key]
        self.gpu.submit(sid, frame)
        self.pins[sid] += 1
        return sid

    def done(self, frame):
        sid = self.gpu.complete(frame)
        self.pins[sid] -= 1
        if not self.pins[sid]:
            del self.pins[sid]
            if sid in self.draining:
                self.draining.remove(sid)
                self.gpu.free(sid)

    def _retire(self, matches):
        for key, sid in list(self.active.items()):
            if matches(key):
                del self.active[key]
                self.gpu.stop(sid)
                if self.pins[sid]:
                    self.draining.add(sid)
                else:
                    self.gpu.free(sid)

    def disconnect(self, client):
        self._retire(lambda key: key[0] == client)

    def mode_change(self, output_name):
        self._retire(lambda key: key[1].name == output_name)
PY
