#!/bin/bash
set -eu
sed -i '/^class History:/,$d' /app/history.py
cat >> /app/history.py <<'PY'
def fold(entries):
    # Order follows delivery. The most recent capture owns the file.
    by_key = {}
    for entry in entries:
        identity = key(entry)
        previous = by_key.pop(identity, None)
        if previous and int(previous.get("gen", 0)) > int(entry.get("gen", 0)):
            entry = previous
        by_key[identity] = entry
    return list(reversed(by_key.values()))


class History:
    def __init__(self, store, limit):
        self.store = store
        self.limit = limit
        self.rows = []
        self.pending = []

    def loaded(self, rows):
        if self.pending is None:
            return
        events, self.pending = self.pending, None
        self.rows = list(rows)
        if events:
            self._publish(events, self.limit)

    def capture(self, entry):
        if self.pending is not None:
            self.pending.append(entry)
        else:
            self._publish([entry], self.limit)

    def clear(self):
        self._publish([], 0)

    def _publish(self, events, limit):
        ordered = fold([*reversed(self.rows), *events])
        rows = ordered[:limit]
        if rows != self.rows:
            self.store.save(rows)
            self.rows = rows
        retired = [r for r in ordered[limit:] if r["type"] == "image"]
        if retired:
            self.store.defer(retired)
PY

cat > /app/prune.py <<'PY'
"""Delete only the retired generation while capture and publication are excluded."""

import json
import re
import stat
import sys
from contextlib import suppress
from pathlib import Path

from store import image_generation, locked


def prune(root, entries):
    images = root / "clipboard-images"
    # The whole cache can disappear before the job opens .lock.
    with suppress(FileNotFoundError), locked(images):
        try:
            rows = json.loads((root / "clipboard-history.json").read_text())
        except (OSError, ValueError):
            return
        if not isinstance(rows, list):
            return
        kept = {r.get("path") for r in rows if isinstance(r, dict) and r.get("type") == "image"}
        for entry in entries:
            path = Path(entry["path"])
            if path.parent != images or str(path) in kept:
                continue
            if not re.fullmatch(r"[0-9a-f]{64}\.png", path.name):
                continue
            try:
                info = path.lstat()
                if not stat.S_ISREG(info.st_mode) or str(info.st_ino) != str(entry.get("inode")):
                    continue
                gen = image_generation(path)
                if gen is not None and gen == entry.get("gen"):
                    path.unlink()
            except FileNotFoundError:
                pass


if __name__ == "__main__":
    prune(Path(sys.argv[1]), json.load(sys.stdin))
PY
