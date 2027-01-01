#!/bin/sh
set -eu
cd "${APP_ROOT:-/app}"
cat > panel.py <<'PY'
"""Manage the answer lifetime separately from the transcript index."""

import json

from usage import scan


def request(action, feed, state, now):
    if action not in ("timer", "refresh", "--force"):
        raise ValueError(action)

    summary = state / "answer.json"
    if action == "timer" and summary.exists():
        saved = json.loads(summary.read_text())
        if 0 <= now - saved["at"] < 20:
            return saved["answer"]

    answer = scan(feed, state / "index.json", action == "--force")
    answer["remaining"] = feed.remaining()
    summary.write_text(json.dumps({"at": now, "answer": answer}))
    return answer
PY

cat > usage.py <<'PY'
"""Resume each transcript at its last complete line."""

from hashlib import sha256
import json

from archive import Stamp, replies, totals


def boundary(feed, name, end):
    width = min(end, 128)
    first = feed.read(name, 0, width)
    last = feed.read(name, end - width, width)
    return sha256(first + last).hexdigest()


def update(feed, name, stamp, old):
    start = 0
    rows = []
    if old:
        before = Stamp(*old["stamp"])
        if stamp == before:
            return old
        same_file = (stamp.dev, stamp.ino) == (before.dev, before.ino)
        if same_file and stamp.size > before.size:
            cursor = old["end"]
            if boundary(feed, name, cursor) == old["boundary"]:
                start = cursor
                rows = old["rows"]

    data = feed.read(name, start)
    end = start + data.rfind(b"\n") + 1
    rows.extend(replies(data))
    return {
        "stamp": list(stamp),
        "end": end,
        "boundary": boundary(feed, name, end),
        "rows": rows,
    }


def scan(feed, index, rebuild):
    previous = {}
    if not rebuild and index.exists():
        previous = json.loads(index.read_text())

    current = {
        name: update(feed, name, stamp, previous.get(name))
        for name, stamp in sorted(feed.files().items())
    }
    index.write_text(json.dumps(current))
    return totals(row for entry in current.values() for row in entry["rows"])
PY
