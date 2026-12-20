#!/bin/bash
set -eu
cat > /app/cutouts.py <<'PY'
from math import floor


def notch(screen, panels, override):
    if not screen["internal"] or screen["edge"] != "top":
        return None
    panel = next((p for p in panels if p["width"] == screen["width"]
                  and p["height"] == screen["height"]), None)
    if not panel or not panel["top"]:
        return None

    scale = screen["scale"]
    width = floor(screen["width"] / scale)
    for value, divisor in ((override, 1), (panel.get("cutoutWidth"), scale)):
        if type(value) is int and 0 < value < width * divisor:
            span = value / divisor
            side = floor((width - span) / 2)
            return side, width - side
    return ()
PY
cat > /app/bar.py <<'PY'
from cutouts import notch


SECTIONS = ("centerBegin", "center", "centerEnd")


def pack(groups, sections, spacing):
    item_gap, section_gap = spacing
    items = {}
    length = 0
    focus = None
    for section in sections:
        start = None
        for name, size in groups.get(section, ()):
            if not size:
                continue
            if start is None:
                if length:
                    length += section_gap
                start = length
            else:
                length += item_gap
            items[name] = length, length + size
            length += size
        if section == "center" and start is not None:
            focus = start + length  # twice the section midpoint
    return items, length, focus or length


def layout(screen, panels, override, groups, margins, spacing):
    width = int(screen["width"] / screen["scale"])
    left, right = margins
    limit = width - right
    result = {}

    def show(items, origin):
        for name, (a, b) in items.items():
            start = max(left, origin + a)
            end = min(limit, origin + b)
            if start < end:
                result[name] = start, end

    cutout = notch(screen, panels, override)
    if cutout:
        before, size, _ = pack(groups, SECTIONS[:1], spacing)
        after, _, _ = pack(groups, SECTIONS[1:], spacing)
        show(before, cutout[0] - spacing[1] - size)
        show(after, cutout[1] + spacing[1])
    else:
        items, size, focus = pack(groups, SECTIONS, spacing)
        if cutout is None:
            # The best origins either fit inside or cover the available interval.
            low, high = sorted((left, limit - size))
            origin = max(low, min((width - focus) // 2, high))
        else:
            left = max(left, (width + 1) // 2)
            origin = limit - size
        show(items, origin)
    return result
PY
