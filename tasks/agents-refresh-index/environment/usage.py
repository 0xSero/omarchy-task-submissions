"""An index of local usage events, shared by short-lived collectors."""

import json

from archive import replies, totals


def scan(feed, index, rebuild):
    previous = {}
    if not rebuild and index.exists():
        previous = json.loads(index.read_text())

    current = {}
    for name, stamp in sorted(feed.files().items()):
        old = previous.get(name)
        signature = [stamp.size, stamp.mtime_ns]
        if old and old["stamp"] == signature:
            current[name] = old
        else:
            current[name] = {
                "stamp": signature,
                "rows": list(replies(feed.read(name))),
            }

    index.write_text(json.dumps(current))
    return totals(row for entry in current.values() for row in entry["rows"])
