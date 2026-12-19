import sys
from copy import deepcopy

sys.path.insert(0, "/app")
from wallpaper import Wallpaper


def expect(actual, *actions):
    assert actual == list(actions), (actual, actions)


def tick(w, opts, supplies, monitors, *actions):
    snapshot = deepcopy((opts, supplies, monitors))
    expect(w.tick(opts, supplies, monitors), *actions)
    assert snapshot == (opts, supplies, monitors), "Modified input snapshot"


panel = {"name": "eDP-1", "dpmsStatus": True}
dock = {"name": "DP-2", "dpmsStatus": 1}
dark = [dock, dict(panel, dpmsStatus=0)]
lit = [panel, dock]
battery = {"type": "Battery", "status": "Discharging"}
ac = [dict(battery, scope="Device"), dict(battery, status="Charging"),
      dict(battery, type="UPS")]
dc = ac + [battery]
still = {"frameRate": 0}
pause = {"paused": True}

# Policy matrix, including restoration of the original choice after charging.
for base, normal in [(0, 0), (5, 5), (15, 15), (30, 30), (12, 30), (False, 30)]:
    for cap, limit in [(-1, 30), (5, 5), (0, 0), (15, 5), ("0", 5)]:
        w = Wallpaper("eDP-1")
        opts = {"frameRate": base, "batteryRate": cap}
        limited = min(normal, limit)
        tick(w, opts, ac, lit, *([("fps", normal)] if normal else []), ("poll", 1))
        expect(w.done(1), ("paint", 1))
        for power, fps, prior in [(dc, limited, normal), ([], normal, limited)]:
            tick(w, opts, power, lit, *([("fps", fps)] if fps != prior else []))
        expect(w.refresh(), ("poll", 2))
        expect(w.refresh())

# A late completion after wake must neither paint nor retire the new request.
w, other = Wallpaper("eDP-1"), Wallpaper("DP-2")
expect(w.refresh())
tick(w, {}, [], None, ("fps", 30), ("poll", 1))
tick(w, {}, dc, dark, ("fps", 0), ("cancel", 1))
tick(other, {}, dc, dark, ("fps", 5), ("poll", 1))
for unreadable in [None, [], [dock], [dict(panel, dpmsStatus="1")]]:
    tick(w, {}, [], unreadable)
    expect(w.refresh())
tick(w, pause, [], lit)
tick(w, still, [], None, ("poll", 2))
expect(w.done(1))
expect(w.refresh())
expect(other.done(1), ("paint", 1))
expect(w.done(2), ("paint", 2))
expect(w.done(2))
expect(w.refresh(), ("poll", 3))
tick(w, still, [], dark, ("cancel", 3))
expect(w.done(3))
tick(w, still, [], lit, ("poll", 4))
tick(w, {}, dc, lit, ("fps", 5))
tick(w, still, dc, lit, ("fps", 0))
expect(w.done(4), ("paint", 4))

# A session lock is global. Fullscreen coverage and DPMS are local.
for blocker in [[panel, dict(dock, solitaryBlockedBy=["X", "LOCK"])],
                [dict(panel, solitary="0xabc"), dock],
                [dict(panel, solitary="A1")], [dict(panel, dpmsStatus=False)]]:
    w = Wallpaper("eDP-1")
    tick(w, {}, [], blocker)
    expect(w.refresh())
    tick(w, {}, dc, [dict(panel, solitary="0x0"), dict(dock, solitary="f")],
         ("fps", 5), ("poll", 1))
    tick(w, {}, dc, [dict(panel, solitary="invalid")])
    tick(w, pause, dc, lit, ("fps", 0), ("cancel", 1))
    tick(w, pause, dc, blocker)
    tick(w, {}, dc, None)
    tick(w, {"frameRate": 15}, [], lit, ("fps", 15), ("poll", 2))
    tick(w, {}, [], blocker, ("fps", 0), ("cancel", 2))
    tick(w, {}, [], blocker)
    expect(w.refresh())
