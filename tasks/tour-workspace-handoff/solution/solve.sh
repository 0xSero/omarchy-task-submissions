#!/bin/bash
set -eu
cd /app
cat > route.py <<'PY'
"""Plan in global workspace numbers. Focus takes a slot on this output."""


def _block(active, layout):
    if "id" in active:
        return (active["id"] - 1) // 10
    for row in layout.splitlines():
        block, connector, _ = row.split("\t", 2)
        if connector == active["monitor"]:
            return int(block)
    return 0


def plan(active, workspaces, layout):
    base = 10 * _block(active, layout)
    busy = {w["id"] for w in workspaces if "id" in w and w["windows"]}
    available = [n for n in range(base + 1, base + 11) if n not in busy]
    if len(available) < 2:
        return None
    here = active.get("id")
    home = here if here in available else available[0]
    away = available[(available.index(home) + 1) % len(available)]
    return {"home": home, "away": away, "focus": None if home == here else home - base}
PY
cat > coach.py <<'PY'
"""The socket reader supplies the cumulative history on each poll."""


def _slot(number):
    return (number - 1) % 10 + 1


def _destination(payload):
    number, _, name = payload.partition(",")
    if not name or not (number.isascii() and number.isdecimal() and number.strip("0")):
        return None
    # Blocks have ten slots. A positive multiple of ten is slot ten.
    return int(number[-1]) or 10


class Lesson:
    def __init__(self, route, active, clients, history):
        self.targets = (_slot(route["away"]), _slot(route["home"]))
        self.closable = {
            c["address"] for c in clients if c["workspace"]["name"] == active["name"]
        }
        self.phase = "close"
        self.cursor = len(history)

    def _matches(self, line):
        event, _, payload = line.partition(">>")
        if self.phase == "close":
            return event == "closewindow" and "0x" + payload in self.closable
        if self.phase == "move" and event == "movewindowv2":
            address, _, destination = payload.partition(",")
            return bool(address) and _destination(destination) == self.targets[0]
        if self.phase == "back" and event == "workspacev2":
            return _destination(payload) == self.targets[1]
        return False

    def poll(self, history):
        # A keypress made before the next prompt cannot answer it.
        fresh = history[self.cursor:]
        self.cursor = len(history)
        if any(self._matches(line) for line in fresh):
            self.phase = {"close": "move", "move": "back", "back": "done"}[self.phase]
        return self.phase
PY
