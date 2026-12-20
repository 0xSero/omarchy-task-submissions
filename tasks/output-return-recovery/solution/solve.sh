#!/bin/bash
set -eu
cat > /app/outputs.py <<'PY'
class Outputs:
    def __init__(self):
        self.connected = False
        self.seen = False

    def edge(self, names):
        connected = any(name and name.strip() for name in names)
        if connected == self.connected:
            return None
        self.connected = connected
        if not connected:
            return 'lost'
        if self.seen:
            return 'returned'
        self.seen = True
        return None
PY

cat > /app/guard.py <<'PY'
from outputs import Outputs


class Guard:
    def __init__(self, bridge):
        self.bridge = bridge
        self.outputs = Outputs()
        self.deadline = None
        self.timer = None
        self.busy = False
        self.generation = 0
        self.closed = False

    def screens(self, names):
        if self.closed:
            return
        edge = self.outputs.edge(names)
        if edge == 'lost':
            self.invalidate()
        elif edge == 'returned':
            self.defer()

    def invalidate(self):
        self.generation += 1
        self.deadline = None
        if self.timer:
            self.timer.cancel()
            self.timer = None

    def close(self):
        self.closed = True
        self.invalidate()

    def defer(self):
        self.deadline = self.bridge.now + 10
        self.dispatch()

    def dispatch(self):
        if self.busy or self.deadline is None:
            return
        if self.bridge.now < self.deadline:
            self.timer = self.bridge.at(self.deadline, self.dispatch)
        else:
            self.timer = None
            self.deadline = None
            self.start('probe')

    def start(self, operation):
        self.busy = True
        generation = self.generation

        def done(code):
            self.busy = False
            if self.closed:
                return
            if generation != self.generation:
                self.dispatch()
            elif operation == 'probe' and code == 1:
                self.start('recover')
            elif operation != 'recover' or code != 0:
                self.defer()

        self.bridge.start(operation, done)
PY
