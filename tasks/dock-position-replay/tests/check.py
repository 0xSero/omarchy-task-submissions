"""Replay commands against physical panels. Check disruption with an independent BFS."""

import copy
import random
import sys
from collections import deque
from itertools import combinations, permutations

sys.path.insert(0, "/app")
from layout import plan


def intersect(a, b):
    # Half-open logical bounds: sharing a single edge costs no space.
    return max(a[0], b[0]) < min(a[2], b[2]) and max(a[1], b[1]) < min(a[3], b[3])


def disjoint(boxes):
    return not any(intersect(a, b) for a, b in combinations(boxes, 2))


def shortest(before, after):
    """Find a shortest path in the space of partial layouts.

    A temporary location away from both layouts can always replace an
    intermediate move, so a parked display can be represented by None.
    """
    if not disjoint(after):
        return None
    queue = deque([(before, 0)])
    seen = {before}
    while queue:
        live, steps = queue.popleft()
        if live == after:
            return steps
        for i, target in enumerate(after):
            if live[i] == target:
                continue
            others = live[:i] + live[i + 1:]
            for box in (target, None):
                if box is not None and any(b and intersect(box, b) for b in others):
                    continue
                new = live[:i] + (box,) + live[i + 1:]
                if new not in seen:
                    seen.add(new)
                    queue.append((new, steps + 1))
    raise AssertionError("no route in test fixture")


checked = 0


def check(title, panels, *, seed=0, legacy=False, extras=False, fallback=False):
    """Build wire data *from* known logical rectangles, never parse the TSV here.

    Each panel is (x, y, logical w, logical h, destination or None). The supplied
    dimensions and target positions are the source of truth for the replay.
    """
    global checked
    rng = random.Random(seed)
    names = [f"DP-{n}" for n in rng.sample(range(1, 90), len(panels))]
    monitors, identities, records = [], {}, []
    initial, final = {}, {}
    for i, (x, y, w, h, pos) in enumerate(panels):
        name = names[i]
        key = name if fallback else f"Studio 24 #{i + 1} · {seed}"
        identities[name] = key
        transform = (seed + i) % 8
        scale = (1, 1.25, 1.5, 2)[(i * 3 + seed // 2) % 4]
        pw, ph = ((h, w) if transform % 2 else (w, h))
        assert int(scale * pw) == scale * pw and int(scale * ph) == scale * ph
        monitors.append(dict(name=name, x=x, y=y, width=int(scale * pw),
                             height=int(scale * ph), scale=scale, transform=transform))
        # A live independent output can explicitly report that it is not a mirror.
        if (seed + i) % 2:
            monitors[-1].update(mirrorOf="none", disabled=False)
        initial[name] = (x, y, x + w, y + h)
        tx, ty = pos or (x, y)
        final[name] = (tx, ty, tx + w, ty + h)
        if extras:
            # A previous settings row is superseded, even by an empty position.
            records.append(f"\t-9000x-9000\t\t0\t{key}")
            # A disconnected screen whose fallback physical identity is now a port.
            records.append(f"\t9999x0\t1\t0\t{name}")
        if pos is not None or extras:
            fields = ["1920x1080@59.94", "" if pos is None else f"{tx}x{ty}", "2"]
            if not legacy or i % 2:
                fields.append("0")
            records.append("\t".join([*fields, key]))
    if extras:
        source = names[0] if names and seed % 2 else 0
        for n, flags in (("HDMI-1", dict(disabled=True)), ("HDMI-2", dict(mirrorOf=source))):
            monitors.append(dict(name=n, x=0, y=0, width=3840, height=2160,
                                 scale=1, transform=0, **flags))
            # Inactive outputs may have old settings but no current physical key.
            if seed % 3:
                identities[n] = "Spare " + n
            records.append(f"\t0x0\t1\t0\tSpare {n}")
    rng.shuffle(monitors)
    settings = "\n".join(records) + "\n"
    snapshot = copy.deepcopy((monitors, identities))
    assert disjoint(initial.values()), title
    optimum = shortest(tuple(initial.values()), tuple(final.values()))
    moves = plan(monitors, identities, settings)
    assert (monitors, identities) == snapshot, (title, "inputs modified")
    if optimum is None:
        assert moves is None, (title, "must refuse a conflicting profile", moves)
    else:
        assert isinstance(moves, list), (title, "expected moves", moves)
        live = initial.copy()
        for move in moves:
            name, x, y = move
            assert name in live and initial[name] != final[name], (title, "unrelated output", name)
            assert type(x) is int and type(y) is int, (title, "logical coordinates", move)
            a, b, c, d = live[name]
            live[name] = (x, y, x + c - a, y + d - b)
            assert disjoint(live.values()), (title, "transient overlap", move, live)
        assert live == final, (title, "wrong destination", live, final)
        assert len(moves) == optimum, (title, "extra display updates", len(moves), optimum)
        again = copy.deepcopy(monitors)
        for m in again:
            if m["name"] in final:
                m["x"], m["y"] = final[m["name"]][:2]
        assert plan(again, identities.copy(), settings) == [], (title, "already restored")
    checked += 1


check("replug", [(0, 0, 1280, 720, (1280, 0)), (1280, 0, 1280, 720, (0, 0))])
check("empty desk", [], extras=True)
check("one step overlaps itself", [(100, 0, 1200, 800, (-100, -50))])
check("move out first", [
    (-1440, 0, 1440, 900, (0, 0)), (0, 0, 1440, 900, (1440, 0)),
    (1440, 0, 1440, 900, (1440, -900)), (0, -900, 1440, 900, None),
], seed=5, legacy=True, extras=True)
check("unconfigured panel", [(0, 0, 1600, 900, (800, 0)), (1600, 0, 800, 1200, None)])
check("last record clears position", [
    (-1280, 0, 1280, 720, None), (0, 0, 1280, 720, (0, 0)),
], seed=6, legacy=True, extras=True)
check("stale settings collide by one pixel", [
    (0, 0, 1600, 900, (500, -80)), (1600, 0, 800, 1200, (2099, 819)),
], seed=3, extras=True)
check("one large panel blocks both small ones", [
    (1200, 0, 600, 900, (0, 0)), (1800, 0, 600, 900, (600, 0)),
    (0, 0, 1200, 1200, (1200, 0)),
], seed=7, legacy=True)
check("two independent swaps", [
    (0, 0, 1440, 900, (1440, 0)), (1440, 0, 1440, 900, (0, 0)),
    (0, 900, 1440, 900, (1440, 900)), (1440, 900, 1440, 900, (0, 900)),
], seed=1, extras=True)
# All 24 permutations of a desk, with a portrait/landscape mix on the wire.
for seed, order in enumerate(permutations(range(4))):
    slots = [(-1280, -720), (0, -720), (-1280, 0), (0, 0)]
    check(f"desk {seed}", [(*xy, 1280, 720, slots[j]) for xy, j in zip(slots, order)],
          seed=seed, legacy=True, extras=True)

# Different widths mean a single destination can span multiple old rectangles.
for seed in range(42):
    rng = random.Random(seed)
    count = 3 + seed % 6
    spans = [rng.choice([640, 864, 1280, 1536]) for _ in range(count)]
    order = rng.sample(range(count), count)
    targets = {}
    left = rng.choice([-400, 0, 200])
    for i in order:
        targets[i] = (left, rng.choice([-120, 0, 120]))
        left += spans[i]
    panels = [(sum(spans[:i]), 0, width, 960, targets[i]) for i, width in enumerate(spans)]
    check(f"uneven row {seed}", panels, seed=seed, legacy=seed % 2, extras=True)

check("connector is the only known identity", [
    (0, 0, 1920, 1080, (-1920, 0)), (1920, 0, 1920, 1080, None),
], fallback=True, legacy=True)


def shelves(boxes, order, count, origin):
    """Pack the same screens in different rows, without requiring a grid."""
    x0, y = origin
    result = {}
    for i in range(0, len(boxes), count):
        row = order[i:i + count]
        x = x0
        for j in row:
            result[j] = (x, y)
            x += boxes[j][0]
        y += max(boxes[j][1] for j in row)
    return result


for seed in range(24):
    rng = random.Random(501 + seed)
    boxes = [rng.choice([(1280, 720), (720, 1280), (1600, 900)]) for _ in range(6)]
    start = shelves(boxes, list(range(6)), 3, (-1280, -720))
    order = rng.sample(range(6), 6)
    end = shelves(boxes, order, 2, (-1080, -1280))
    panels = [(*start[i], *boxes[i], end[i]) for i in range(6)]
    check(f"desk rows {seed}", panels, seed=seed, extras=True, legacy=True)

print(f"{checked} layouts passed")
