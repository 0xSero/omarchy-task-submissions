"""Independent small-scene oracle plus large constructed cases with known witnesses."""
from copy import deepcopy
from random import Random
import sys

sys.path.insert(0, "/app")
import picker
import scene


def require(ok, case):
    if not ok:
        raise AssertionError(case)


def monitor(active, special=0, mirror="none", focus=False):
    return {"focused": focus, "activeWorkspace": {"id": active},
            "specialWorkspace": {"id": special}, "mirrorOf": mirror, "scale": 1.6}


def window(workspace, box, **flags):
    return {"workspace": {"id": workspace}, "at": list(box[:2]),
            "size": list(box[2:]), **flags}


def snapshot(outputs, windows, expected):
    original = deepcopy((outputs, windows))
    got = scene.rectangles(outputs, windows)
    require(got == expected, ("wrong hints", got, expected))
    require((outputs, windows) == original, "snapshot changed")
    return got


def scenes():
    a, b, c, d = (-7, -2, 6, 6), (-5, -2, 4, 6), (0, -1, 7, 5), (1, 0, 4, 4)
    left, right = monitor(9, -72), monitor(2, -18, focus=True)
    outputs = [left, monitor(8, -11, "DP-1"), right]
    windows = [
        window(-18, d, hidden=True), window(9, a), window(-11, d),
        window(-72, b), window(-4, d, hidden=False), window(2, c),
        window(8, b), window(-72, a), window(9, c, mapped=False),
        window(0, b), window(9, (1, 1, 0, 9)), window(-18, d, mapped=True),
        window(9, (2, 0, 7, -1)),
    ]
    yield snapshot(outputs, windows, [a, b, c, d])
    # Same clients, different frame. The closed special client still says visible.
    right["specialWorkspace"] = None
    left.pop("specialWorkspace")
    left.pop("mirrorOf")
    yield snapshot(outputs, windows, [a, c])
    right["specialWorkspace"] = {"id": 0}
    left["mirrorOf"] = None
    yield snapshot(outputs, windows, [a, c])
    yield snapshot([monitor(2, -18, "DP-2")], windows, [])
    yield snapshot([], [], [])
    # Visible B occurs before visible A even though A has a stale earlier duplicate.
    yield snapshot([monitor(9)], [window(2, a), window(9, b), window(9, a)], [b, a])


def owner(boxes, point):
    # Independent pixel model. Compare area only, preserving the first equal area.
    px, py = point
    hits = [r for r in boxes if 0 <= px - r[0] < r[2] and 0 <= py - r[1] < r[3]]
    return min(hits, key=lambda b: b[2] * b[3], default=None)


def move(boxes, start, direction, expected):
    result = picker.hop(boxes, start, direction)
    case = ("warp", boxes, start, direction, result, expected)
    if expected is None:
        require(result is None, case)
        return
    require(isinstance(result, tuple) and len(result) == 2 and
            all(type(v) is int for v in result), case)
    require(owner(boxes, result) == expected, case)
    require(picker.pick(boxes, result) == expected, ("Return after Tab", case))
    x, y, w, h = expected
    center = x + w // 2, y + h // 2
    if owner(boxes, center) == expected:
        require(result == center, ("off center", case))


def small(boxes):
    saved = deepcopy(boxes)
    # All generated boxes fit here. Every possible highlight gets a witness.
    witnesses = {}
    for y in range(-8, 13):
        for x in range(-10, 15):
            pixel = x, y
            expected = owner(saved, pixel)
            actual = picker.pick(boxes, pixel)
            require(actual == expected, ("hover", boxes, pixel, actual, expected))
            witnesses.setdefault(expected, pixel)
    outside = witnesses.pop(None)
    order = sorted(witnesses, key=lambda r: (r[1], r[0], r[2], r[3]))
    for step in (1, -1):
        move(boxes, outside, step, (order[0 if step == 1 else -1] if order else None))
        for i, box in enumerate(order):
            move(boxes, witnesses[box], step, order[(i + step) % len(order)])
    require(boxes == saved, "pick or hop reordered the next request")


def generated():
    rng = Random(17263)
    for i in range(96):
        # Labels with a known source, independent of the implementation's workspace joins.
        special = -(13 + i % 42)
        outputs = [monitor(8, special, focus=i % 2 == 0), monitor(4, focus=i % 2 == 1),
                   monitor(5, -91, "HDMI-A-1")]
        labels = [(8, {}, True), (4, {}, True), (special, {}, True), (-99, {}, False),
                  (4, {"mapped": False}, False), (special, {"hidden": True}, False),
                  (0, {}, False), (-91, {}, False)]
        rng.shuffle(outputs)
        inputs, want = [], []
        for _ in range(8 + i % 11):
            workspace, flags, visible = rng.choice(labels)
            rect = (rng.randint(-8, 4), rng.randint(-6, 4), rng.randint(1, 9), rng.randint(1, 8))
            inputs.append(window(workspace, rect, **flags))
            if visible and rect not in want:
                want.append(rect)
        yield snapshot(outputs, inputs, want)


def big():
    # A portrait of the same crop at several logical sizes. All but one
    # interior pixel is covered. No fixed grid, corner or edge probe sees it.
    rng = Random(2047)
    for ox, oy, width, height in [(-3840, 40, 3800, 2056), (0, -3810, 1960, 3720),
                                   (125, -13, 7670, 4212)]:
        for _ in range(5):
            dx = rng.randrange(25, width - 35)
            dy = rng.randrange(25, height - 35)
            target = (ox, oy, width, height)
            left = (ox, oy, dx, height)
            right = (ox + dx + 1, oy, width - dx - 1, height)
            above = (ox, oy, width, dy)
            below = (ox, oy + dy + 1, width, height - dy - 1)
            boxes = [right, target, left, below, above]
            rng.shuffle(boxes)
            witness = ox + dx, oy + dy
            require(picker.pick(boxes, witness) == target, ("slit", witness))
            # At (ox, oy), reading order is left, above, target. 'above'
            # is selectable in the uncovered column next to the left tile.
            move(boxes, (ox + dx, oy), 1, target)
            move(boxes, (ox + width - 1, oy + dy), -1, target)
            # Fill the pinhole. Both directions must skip this fully buried box.
            boxes.append((*witness, 1, 1))
            move(boxes, (ox + dx, oy), 1, right)
            move(boxes, (ox + width - 1, oy + dy), -1, above)


if __name__ == "__main__":
    for layout in scenes():
        small(layout)
    for layout in [
        [(1, 0, 6, 2), (2, -1, 3, 4)],
        [(2, -1, 3, 4), (1, 0, 6, 2)],
        [(0, 0, 8, 4), (0, 0, 4, 4), (4, 0, 4, 4)],
        [(-8, 2, 9, 5), (-7, 2, 8, 5), (3, 3, 2, 2)],
        [(0, 0, 1, 1)], [(0, 0, 8, 8), (0, 0, 2, 2), (2, 2, 4, 4)],
    ]:
        small(layout)
    for layout in generated():
        small(layout)
    big()
    print("108 small snapshots and 15 paired pinholes passed")
