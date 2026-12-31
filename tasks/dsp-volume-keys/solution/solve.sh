#!/bin/sh
set -eu
cat > /app/sink.py <<'PY'
import json
import subprocess
import sys


def pactl(*args):
    return subprocess.check_output(["pactl", *args], text=True).strip()


def rows(kind):
    return json.loads(pactl("-f", "json", "list", kind))


def resolve(name=None):
    if name is None:
        name = pactl("get-default-sink")
    nodes = {node["index"]: node for node in rows("sinks")}
    starts = [node for node in nodes.values() if node["name"] == name]
    if len(starts) != 1:
        raise ValueError("no unique output")
    node, seen = starts[0], set()
    playback = None
    while not node["name"].startswith(("alsa_output.", "bluez_output.")):
        group = node["properties"].get("node.link-group")
        if not group or group in seen:
            raise ValueError("orphan or loop")
        seen.add(group)
        if playback is None:
            playback = rows("sink-inputs")
        edges = [r["sink"] for r in playback
                 if r["properties"].get("node.link-group") == group]
        if len(edges) != 1 or edges[0] not in nodes:
            raise ValueError("incomplete route")
        node = nodes[edges[0]]
    return node


if __name__ == "__main__":
    if len(sys.argv) > 2:
        sys.exit(2)
    try:
        print(resolve(*sys.argv[1:])["name"])
    except (ValueError, subprocess.CalledProcessError):
        sys.exit(1)
PY

cat > /app/keys.py <<'PY'
import subprocess
import sys

from sink import pactl, resolve, rows

NORM = 65536


def levels(node):
    return [v["value"] for v in node["volume"].values()]


def percent(peak):
    return (peak * 100 + NORM // 2) // NORM


def apply(action):
    node = resolve()
    name = node["name"]
    if action == "mute-toggle":
        pactl("set-sink-mute", name, "toggle")
    else:
        old = levels(node)
        peak = max(old)
        if action == "lower" or peak < NORM:
            delta = 5 if action == "raise" else -5
            step = max(0, percent(peak) + delta)
            if delta > 0:
                step = min(step, 100)
            target = step * NORM // 100
            new = [(v * target + peak // 2) // peak if peak else target for v in old]
            pactl("set-sink-volume", name, *map(str, new))
        pactl("set-sink-mute", name, "0")

    actual = next(n for n in rows("sinks") if n["index"] == node["index"])
    print(name, percent(max(levels(actual))), "muted" if actual["mute"] else "live")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in {"raise", "lower", "mute-toggle"}:
        sys.exit(2)
    try:
        apply(sys.argv[1])
    except (ValueError, subprocess.CalledProcessError):
        sys.exit(1)
PY
