#!/bin/bash
set -eu
cd /app

cat > registry.py <<'PY'
class Registry:
    def __init__(self, first, limit=256):
        self.next_cookie = first or 1
        self.limit = limit
        self.live = {}

    def inhibit(self, sender, app, reason):
        if len(self.live) >= self.limit:
            raise OverflowError("registry full")
        while self.next_cookie in self.live:
            self.next_cookie = self.next_cookie % 0xffffffff + 1
        cookie = self.next_cookie
        self.next_cookie = cookie % 0xffffffff + 1
        self.live[cookie] = (sender, app, reason)
        return cookie

    def release(self, sender, cookie):
        if cookie in self.live and self.live[cookie][0] == sender:
            del self.live[cookie]

    def owner_changed(self, name, old, new):
        if name.startswith(":") and name == old and not new:
            self.live = {k: row for k, row in self.live.items() if row[0] != old}

    def rows(self):
        return [{"app": app, "reason": reason} for _, app, reason in self.live.values()]
PY

cat > bridge.py <<'PY'
class Bridge:
    def __init__(self, bus, publish):
        self.bus = bus
        self.publish = publish
        self.owner = object()  # the first observation may be None
        self.lease = None
        self.cancel = None
        self.last = None

    def show(self, rows):
        if rows != self.last:
            self.last = rows
            self.publish(rows)

    def owner_changed(self, owner):
        if owner == self.owner:
            return
        self.owner = owner
        self.lease = lease = object()
        if self.cancel is not None:
            self.cancel()
            self.cancel = None
        if owner is None:
            self.show([])
            return

        received_change = False

        def changed(rows):
            nonlocal received_change
            if lease is self.lease:
                received_change = True
                self.show(rows)

        def initial(rows):
            if lease is self.lease and not received_change:
                self.show(rows)

        self.cancel = self.bus.listen(owner, changed)
        self.bus.snapshot(owner, initial)
PY
