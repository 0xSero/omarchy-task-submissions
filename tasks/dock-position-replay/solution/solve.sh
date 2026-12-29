#!/bin/bash
set -eu
cat > /app/positions.py <<'PY'
def positions(settings):
    saved = {}
    for row in settings.splitlines():
        if not row:
            continue
        fields = row.split("\t")
        pos, key = fields[1], fields[-1]
        if pos:
            saved[key] = tuple(map(int, pos.split("x")))
        else:
            saved.pop(key, None)
    return saved
PY
cat > /app/layout.py <<'PY'
from itertools import combinations

from positions import positions


def overlap(a, b):
    x, y, w, h = a
    u, v, r, s = b
    return x < u + r and u < x + w and y < v + s and v < y + h


def plan(monitors, identities, settings):
    saved = positions(settings)
    start, end = {}, {}
    for m in monitors:
        if m.get("disabled") or m.get("mirrorOf", "none") != "none":
            continue
        name = m["name"]
        w, h = (round(m[k] / m["scale"]) for k in ("width", "height"))
        if m["transform"] % 2:
            w, h = h, w
        xy = m["x"], m["y"]
        start[name] = (*xy, w, h)
        end[name] = (*saved.get(identities[name], xy), w, h)

    if any(overlap(a, b) for a, b in combinations(end.values(), 2)):
        return None
    moving = [k for k in start if start[k] != end[k]]
    if not moving:
        return []

    # An output can finish as soon as all its blockers have left their
    # initial positions. Final positions never block each other.
    blockers = {
        k: {j for j in moving if j != k and overlap(end[k], start[j])}
        for k in moving
    }
    edge = max(x + w for x, _, w, _ in (*start.values(), *end.values()))

    # Each output moved more than once costs at least one extra command.
    # Parking those outputs outside both layouts costs exactly one each.
    # Try subsets in increasing size, then drain all eligible final moves.
    for count in range(len(moving) + 1):
        for parked in combinations(moving, count):
            moves = []
            x = edge
            for k in parked:
                moves.append((k, x, start[k][1]))
                x += start[k][2]
            pending = set(moving).difference(parked)
            while pending:
                ready = next((k for k in moving
                              if k in pending and blockers[k].isdisjoint(pending)), None)
                if ready is None:
                    break
                pending.remove(ready)
                moves.append((ready, *end[ready][:2]))
            else:
                return moves + [(k, *end[k][:2]) for k in parked]
PY
