#!/bin/sh
set -eu
cat > /app/scene.py <<'PY'
"""Window hints from a frozen pair of Hyprland-style snapshots."""


def rectangles(monitors, clients):
    shown = set()
    for output in monitors:
        if output.get("mirrorOf") not in (None, "none"):
            continue
        shown.add(output["activeWorkspace"]["id"])
        special_id = (output.get("specialWorkspace") or {}).get("id")
        if special_id:
            shown.add(special_id)

    hints = {}
    for item in clients:
        if item["workspace"]["id"] not in shown:
            continue
        if item.get("hidden") or not item.get("mapped", True):
            continue
        if min(item["size"]) > 0:
            hints[(*item["at"], *item["size"])] = None
    return list(hints)
PY
cat > /app/picker.py <<'PY'
"""Tab destinations must round-trip through the same hit test as Return."""


def _priority(boxes):
    # Stable sort preserves the first hint on equal areas.
    return sorted(boxes, key=lambda r: r[2] * r[3])


def pick(boxes, point):
    px, py = point
    for box in _priority(boxes):
        x, y, w, h = box
        if x <= px < x + w and y <= py < y + h:
            return box
    return None


def _aim(target, ahead):
    """Find an exposed pixel using a vertical sweep over higher priority boxes."""
    x, y, w, h = target
    center = x + w // 2, y + h // 2
    if pick(ahead, center) is None:
        return center

    # Inside the target a clear column run can only begin at the left
    # edge or where a cover ends. Ignore empty intersections.
    starts = {x}
    covers = []
    for a, b, width, height in ahead:
        right, bottom = a + width, b + height
        if a < x + w and right > x and b < y + h and bottom > y:
            covers.append((b, bottom, a, right))
            if right < x + w:
                starts.add(right)
    covers.sort()
    for column in sorted(starts):
        row = y
        for top, bottom, left, right in covers:
            if top > row:
                break
            if left <= column < right:
                row = max(row, bottom)
        if row < y + h:
            return column, row
    return None


def hop(boxes, point, step):
    priority = _priority(boxes)
    before = {box: i for i, box in enumerate(priority)}
    order = sorted(boxes, key=lambda b: (b[1], b[0], b[2], b[3]))
    current = pick(boxes, point)
    start = order.index(current) if current else (-1 if step == 1 else 0)
    for distance in range(1, len(order) + 1):
        target = order[(start + step * distance) % len(order)]
        pos = _aim(target, priority[:before[target]])
        if pos is not None:
            return pos
    return None
PY
