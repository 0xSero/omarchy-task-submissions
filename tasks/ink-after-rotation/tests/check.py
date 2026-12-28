"""Check the public stream only. No state inspection or hardware is needed."""
from copy import deepcopy
from fractions import Fraction
from itertools import permutations, product
import sys

sys.path.insert(0, "/app")
from ink import Ink

BOUNDS = (0, 100, 0, 100)
SYNC = ("syn",)
LID = dict(name="eDP-1", x=0, y=0, width=1440, height=900, transform=0, focused=True)
PAD = dict(name="DP-2", x=-800, y=40, width=800, height=480, transform=0)
TURN = dict(PAD, x=-480, width=480, height=800, transform=1)
checks = 0


def expect(ink, event, *expected):
    global checks
    before = deepcopy(event)
    actual = ink.feed(event)
    assert event == before, ("modified input", before)
    assert actual == list(expected), (before, list(expected), actual)
    assert isinstance(actual, list)
    for command in actual:
        assert isinstance(command, tuple) and all(type(n) is int for n in command[1:])
    checks += 1


def quiet(ink, *events):
    for event in events:
        expect(ink, event)


def desk():
    ink = Ink("DP-2", BOUNDS)
    expect(ink, ("layout", [LID, PAD]))
    return ink


def demo():
    ink = desk()
    quiet(ink, ("id", 0), ("x", 20), ("y", 30),
          ("slot", 3), ("id", 9), ("x", 70), ("y", 25))
    expect(ink, SYNC, ("down", 0, 0, -640, 184), ("down", 3, 9, -240, 160))
    expect(ink, ("x", 76))
    expect(ink, ("layout", [TURN, LID]), ("cancel", 0, 0), ("cancel", 3, 9))
    quiet(ink, SYNC, ("y", 50), SYNC, ("layout", [LID]), ("x", 85), SYNC,
          ("layout", [LID, TURN]), ("id", -1), SYNC, ("id", 18), ("y", 60))
    expect(ink, SYNC, ("down", 3, 18, -288, 720))


def point(row, limits, x, y):
    # Independent orientation table and rational arithmetic, including flipped outputs.
    left, right, top, bottom = limits
    u = min(1, max(0, Fraction(x - left, right - left)))
    v = min(1, max(0, Fraction(y - top, bottom - top)))
    orientations = [(u, v), (1-v, u), (1-u, 1-v), (v, 1-u),
                    (1-u, v), (1-v, 1-u), (u, 1-v), (v, u)]
    px, py = orientations[row["transform"]]
    w, h = row["width"], row["height"]
    return row["x"] + min(w - 1, int(px * w)), row["y"] + min(h - 1, int(py * h))


def edges():
    for angle, (w, h), limits in product(range(8), [(100, 30), (653, 901), (1, 7)],
                                         [BOUNDS, (-5, 2037, 801, 4512)]):
        row = dict(PAD, name="HDMI-A-1", x=373, y=-921, width=w, height=h, transform=angle)
        ink = Ink(row["name"], limits)
        quiet(ink, ("layout", [LID, row]), ("id", 0))
        a, b, c, d = limits
        previous = None
        for x, y in product([a, b, a-2, b+3, a+1, a+29, a+30, b-1],
                            [c, c+1, d-1, d, d+7, c-10, c+43]):
            quiet(ink, ("x", x), ("y", y))
            xy = point(row, limits, x, y)
            if xy == previous:
                expect(ink, SYNC)
            else:
                verb = "down" if previous is None else "move"
                expect(ink, SYNC, (verb, 0, 0, *xy))
            previous = xy


def frames():
    for order in permutations((0, 3, 11)):
        ink = desk()
        for s in order:
            quiet(ink, ("slot", s), ("id", s), ("x", 99), ("x", s), ("y", 25))
        expect(ink, SYNC, *(("down", s, s, -800 + 8*s, 160) for s in sorted(order)))
        # Slot selection survives SYN. No transient point should escape.
        quiet(ink, ("y", 90), ("y", 25), SYNC, ("x", 50))
        expect(ink, SYNC, ("move", order[-1], order[-1], -400, 160))
        quiet(ink, ("slot", 11), ("id", -1), ("slot", 3), ("id", 3), ("x", 1),
              ("slot", 0), ("id", -1), ("id", 0), ("x", 0))
        expect(ink, SYNC, ("up", 0, 0), ("down", 0, 0, -800, 160),
               ("move", 3, 3, -792, 160), ("up", 11, 11))
        quiet(ink, ("id", 49), ("id", 77), ("y", 50))
        expect(ink, SYNC, ("up", 0, 0), ("down", 0, 77, -800, 280))
        quiet(ink, ("slot", 2), ("id", 1), ("x", 30), SYNC, ("id", -1), SYNC,
              ("id", 2), ("y", 65))
        expect(ink, SYNC, ("down", 2, 2, -560, 352))
        quiet(ink, ("slot", 8), ("id", 8), ("x", 30), ("y", 40), ("id", -1), SYNC)


def interrupts():
    changes = [dict(PAD, x=-801), dict(PAD, y=0), dict(PAD, height=475),
               dict(PAD, width=799), dict(PAD, transform=2), None]
    for replacement, cut in product(changes, range(4)):
        ink = desk()
        quiet(ink, ("id", 37), ("x", 24), ("y", 25))
        expect(ink, SYNC, ("down", 0, 37, -608, 160))
        # The display notification may split the pending input report anywhere.
        pending = [("x", 30), ("id", -1), ("id", 37)]
        quiet(ink, *pending[:cut])
        outputs = [LID] + ([replacement] if replacement else [])
        expect(ink, ("layout", outputs), ("cancel", 0, 37))
        quiet(ink, ("layout", [PAD, LID]), *pending[cut:])
        if cut < 3:
            expect(ink, SYNC, ("down", 0, 37, -560, 160))
        else:
            quiet(ink, SYNC, ("id", 37), ("x", 40), SYNC)
            # A held finger cannot block a different finger.
            quiet(ink, ("slot", 7), ("id", 6), ("x", 25), ("y", 0))
            expect(ink, SYNC, ("down", 7, 6, -600, 40))
            quiet(ink, ("slot", 0), ("id", 3))
            expect(ink, SYNC, ("down", 0, 3, -480, 160))

    ink = desk()
    quiet(ink, ("x", 10), ("id", 1), ("y", 25), ("layout", [dict(PAD, focused=True)]))
    expect(ink, SYNC, ("down", 0, 1, -720, 160))
    quiet(ink, ("x", 11), ("layout", [dict(LID, x=5), dict(PAD, serial="abc")]))
    expect(ink, SYNC, ("move", 0, 1, -712, 160))
    expect(ink, ("layout", []), ("cancel", 0, 1))
    quiet(ink, ("id", 2), ("y", 50), SYNC, ("layout", [LID]), SYNC,
          ("layout", [PAD]), SYNC, ("x", 27), SYNC, ("id", -1), SYNC, ("id", 2))
    expect(ink, SYNC, ("down", 0, 2, -584, 280))


def interrupted_press():
    # Rotation can split the very first X and Y, before any visible stroke.
    ink = desk()
    quiet(ink, ("slot", 5), ("id", 0), ("x", 20), ("layout", [TURN, LID]),
          ("y", 50), SYNC, ("id", 0), SYNC, ("id", -1), ("id", 0))
    expect(ink, SYNC, ("down", 5, 0, -240, 200))
    quiet(ink, ("id", -1))
    expect(ink, SYNC, ("up", 5, 0))
    quiet(ink, SYNC)


def video_cable():
    # USB stays connected as the video cable is pulled. A fresh press here
    # must never be sent to the laptop, even for one frame.
    ink = desk()
    quiet(ink, ("layout", [LID]), ("id", 10), ("x", 50), ("y", 25), SYNC,
          ("y", 75), SYNC, ("layout", [dict(LID, x=-7)]), SYNC,
          ("layout", [LID, PAD]), SYNC, ("x", 20), SYNC, ("id", -1), SYNC,
          ("id", 11), ("x", 45))
    expect(ink, SYNC, ("down", 0, 11, -440, 400))
    expect(ink, ("layout", [LID]), ("cancel", 0, 11))
    quiet(ink, ("slot", 1), ("id", 2), ("x", 41), ("y", 12), SYNC,
          ("layout", [TURN]), SYNC, ("id", -1), SYNC)


def recovered():
    a = Ink("DP-2", BOUNDS)
    b = desk()
    quiet(a, ("id", 5), ("x", 8), ("y", 9), SYNC, ("layout", [PAD]), SYNC)
    quiet(b, ("id", 5), ("x", 22), ("y", 50), ("slot", 4), ("id", 7), ("x", 80), ("y", 75))
    expect(b, SYNC, ("down", 0, 5, -624, 280), ("down", 4, 7, -160, 400))
    quiet(b, ("y", 0), ("id", -1), ("slot", 2), ("id", 1))
    state = {9: (23, 3, 4), 4: (-1, 91, None), 0: (5, 20, 30)}
    expect(b, ("resync", 9, state), ("cancel", 0, 5), ("cancel", 4, 7))
    quiet(b, SYNC, ("x", 41), ("id", 23), SYNC, ("id", 6), ("y", 0))
    expect(b, SYNC, ("down", 9, 6, -472, 40))
    quiet(b, ("slot", 4), ("id", 7), SYNC, ("y", 25))
    expect(b, SYNC, ("down", 4, 7, -72, 160))
    quiet(a, ("id", 55), ("y", 25))
    expect(a, SYNC, ("down", 0, 55, -736, 160))
    expect(b, ("resync", 4, {}), ("cancel", 4, 7), ("cancel", 9, 6))
    quiet(b, ("id", 7), ("y", 25), SYNC, ("x", 0))
    expect(b, SYNC, ("down", 4, 7, -800, 160))
    quiet(b, SYNC)
    assert state == {9: (23, 3, 4), 4: (-1, 91, None), 0: (5, 20, 30)}


if __name__ == "__main__":
    for test in (demo, frames, interrupts, interrupted_press, video_cable, recovered, edges):
        test()
        print(test.__name__, "ok")
    print(checks, "event checks")
