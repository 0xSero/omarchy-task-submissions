import sys
from copy import deepcopy
from fractions import Fraction
from random import Random

sys.path.insert(0, "/app")
from bar import layout
from cutouts import notch


ORDER = ("centerBegin", "center", "centerEnd")


def ribbon(groups, sections, spacing):
    # Model the printed pixels, including blank columns, rather than box offsets.
    strip = []
    for key in sections:
        row = []
        for name, count in groups.get(key, []):
            if count:
                if row:
                    row.extend([None] * spacing[0])
                row.extend([(key, name)] * count)
        if row and strip:
            strip.extend([None] * spacing[1])
        strip.extend(row)
    return strip


def image(width, cut, groups, margins, spacing):
    left, right = margins
    stop = width - right
    pixels = [None] * width

    def paint(strip, x):
        for index, cell in enumerate(strip, x):
            if left <= index < stop:
                pixels[index] = cell

    if cut:
        prefix = ribbon(groups, ORDER[:1], spacing)
        paint(prefix, cut[0] - spacing[1] - len(prefix))
        paint(ribbon(groups, ORDER[1:], spacing), cut[1] + spacing[1])
    else:
        strip = ribbon(groups, ORDER, spacing)
        if cut is None:
            middle = [i for i, cell in enumerate(strip) if cell and cell[0] == "center"]
            preferred = (width - len(strip)) // 2
            if middle:
                preferred = (width - middle[0] - middle[-1] - 1) // 2

            def score(x):
                visible = max(0, min(stop, x + len(strip)) - max(left, x))
                return visible, -abs(x - preferred)

            paint(strip, max(range(-len(strip), width + 1), key=score))
        else:
            paint(strip, stop - len(strip))
            for i in range((width + 1) // 2):
                pixels[i] = None

    result = {}
    for x, cell in enumerate(pixels):
        if cell:
            name = cell[1]
            start = result[name][0] if name in result else x
            result[name] = (start, x + 1)
    return result


def check(screen, panels, override, expected_cut, groups, margins=(6, 8), spacing=(2, 3)):
    args = (screen, panels, override, groups, margins, spacing)
    initial = deepcopy(args)
    actual_cut = notch(screen, panels, override)
    assert actual_cut == expected_cut, ("notch", initial[:3], expected_cut, actual_cut)
    assert args == initial, "notch changed its inputs"
    width = int(screen["width"] / screen["scale"])
    expected = image(width, expected_cut, groups, margins, spacing)
    actual = layout(*args)
    assert actual == expected, ("visible intervals", initial, expected, actual)
    assert args == initial, "layout changed its inputs"


screen = dict(width=301, height=196, scale=1.5, internal=True, edge="top")
external = dict(screen, internal=False)
panel = dict(width=301, height=196, top=12, cutoutWidth=31)
other = dict(panel, height=188, cutoutWidth=60)
unknown = dict(width=301, height=196, top=12)
groups = {
    "centerEnd": [("tail", 15)],
    "center": [("main", 30)],
    "centerBegin": [("one", 20), ("hidden", 0), ("two", 11)],
}

# Flat baselines, including asymmetric outer sections and nonmatching modes.
check(external, [panel], None, None, groups)
check(screen, [], None, None, {})
check(screen, [dict(panel, top=0)], None, None, groups)
check(screen, [other], None, None, groups)
check(screen, [dict(panel, width=300)], 24, None, groups)
for output in (external, dict(screen, edge="bottom")):
    check(output, [panel], 24, None, groups, (80, 12))
    check(output, [unknown], 24, None, groups, (65, 77))

# Same physical width as another mode. Fractional cutout edges must both clear.
check(screen, [other, panel], None, (89, 111), groups)
check(screen, [panel], 25, (87, 113), groups)
check(screen, [unknown], 25, (87, 113), groups)
check(screen, [unknown], None, (), groups, (0, 57))
for bad in (0, -4, True, 7.5, "20", 200, 225):
    check(screen, [panel], bad, (89, 111), groups)
    check(screen, [unknown], bad, (), groups)
for bad in (0, None, -5, False, True, 12.5, "16", 300, 401):
    check(screen, [dict(panel, cutoutWidth=bad)], None, (), groups)

# Exact fit. Grow each lane separately, move the widget, then free space again.
for prefix, main in ((20, 30), (21, 30), (20, 31), (48, 92), (0, 0), (20, 30)):
    groups["centerBegin"][0] = ("one", prefix)
    groups["center"][0] = ("main", main)
    check(screen, [panel], None, (89, 111), groups, (53, 38))
    check(external, [panel], None, None, groups, (53, 38))
groups["centerBegin"].append(groups["center"].pop())
check(screen, [panel], None, (89, 111), groups)
check(external, [panel], None, None, groups)
check(screen, [panel], 164, (18, 182), groups, (11, 9), (4, 6))
check(screen, [panel], 18, (91, 109), groups, (130, 0), (0, 0))
check(screen, [panel], 18, (91, 109), groups, (0, 200), (6, 3))

# Repeatable combinations of screen parity, scaling, missing groups and pressure.
rng = Random(482)
for n in range(120):
    scale = (1, 1.25, 1.5, 1.75, 2, 2.25)[n % 6]
    native = rng.randint(220, 620)
    width = int(native / scale)
    screen = dict(screen, width=native, scale=scale)
    span = rng.randint(1, native - 3)
    panel = dict(panel, width=native, cutoutWidth=span)
    side = int((width - Fraction(span) / Fraction(scale)) / 2)
    groups = {
        key: [(f"unit {n}-{k}-{j}", rng.choice([0, 1, 13, 23, 55, 91]))
              for j in range(rng.randrange(5))]
        for k, key in enumerate(reversed(ORDER)) if rng.randrange(5)
    }
    margins = (rng.randint(0, width // 2), rng.randint(0, width // 2))
    spacing = (rng.randrange(6), rng.randrange(10))
    check(screen, [panel], None, (side, width - side), groups, margins, spacing)
    check(screen, [dict(panel, cutoutWidth=None)], None, (), groups, margins, spacing)
    check(dict(screen, internal=False), [panel], 3, None, groups, margins, spacing)
