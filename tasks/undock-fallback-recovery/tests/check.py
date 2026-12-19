import sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd()))
from recover import Recovery


def row(name, disabled=False, width=1920, height=1080):
    return dict(name=name, disabled=disabled, width=width, height=height)


panel = row("eDP-2", True, 0, 0)
safe = [row("FALLBACK"), panel, row("DP-3", True), row("HDMI-A-1", width=0)]


class Replay:
    def __init__(self):
        self.disabled = True
        self.lid_open = True
        self.rows = safe
        self.connected = False
        self.result = True
        self.calls = []
        self.recovery = Recovery(self)

    def probe(self, value):
        assert self.disabled and self.lid_open
        if isinstance(value, OSError):
            raise value
        return value

    def monitors(self):
        return self.probe(self.rows)

    def external_connected(self):
        return self.probe(self.connected)

    def enable(self, name):
        assert self.disabled
        self.calls.append(name)
        return self.probe(self.result)

    def clear(self):
        assert self.disabled
        self.disabled = False
        self.calls.append("clear")

    def tick(self, expected=False):
        assert self.recovery.tick() is expected


for key, value in [
    ("disabled", False), ("lid_open", False), ("lid_open", None),
    ("connected", True), ("connected", None), ("connected", OSError()),
    ("rows", None), ("rows", OSError()), ("rows", []), ("rows", {}),
    ("rows", [panel, row("DP-1")]), ("rows", [row("FALLBACK")]),
    ("rows", [panel, row("DSI-2")]), ("rows", [panel, {}]),
    ("rows", [panel, row("", True)]), ("rows", [panel, row("DP-1", 1)]),
    ("rows", [panel, row("DP-1", True, -1)]),
    ("rows", [panel, row("DP-1", True, False)]),
    ("rows", [panel, row("FALLBACK-2")]),
]:
    d = Replay()
    d.tick()
    original = getattr(d, key)
    setattr(d, key, value)
    d.tick()
    setattr(d, key, original)
    d.tick()
    assert not d.calls
    d.tick(True)
    d.tick()
    assert d.calls == ["eDP-2", "clear"] and not d.disabled

for name in ["LVDS-1", "DSI-3", "eDP-7"]:
    d = Replay()
    d.tick()
    d.rows = [row(name, height=0)]
    d.tick()
    assert not d.calls
    for result in [False, OSError()]:
        d.result = result
        d.tick()
        assert d.disabled
    d.result = True
    d.tick(True)
    assert d.calls == [name, name, name, "clear"]
    d.disabled = True
    d.rows = [row(name)]
    d.tick()
    d.tick(True)
    assert d.calls[-2:] == ["clear", "clear"]
