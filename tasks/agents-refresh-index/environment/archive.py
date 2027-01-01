"""Read-only transcript adapter and the panel's existing accounting rules."""

import json
from typing import NamedTuple


class Stamp(NamedTuple):
    dev: int
    ino: int
    size: int
    mtime_ns: int


class Archive:
    def __init__(self, root):
        self.root = root

    def remaining(self):
        return int((self.root / "remaining").read_text())

    def files(self):
        files = {}
        for path in self.root.rglob("*.jsonl"):
            stat = path.stat()
            name = path.relative_to(self.root).as_posix()
            files[name] = Stamp(stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)
        return files

    def read(self, name, offset=0, size=-1):
        with (self.root / name).open("rb") as stream:
            stream.seek(offset)
            return stream.read(size)


def replies(data):
    """Extract the accounting fields from complete LF-terminated records."""
    for line in data.split(b"\n")[:-1]:
        try:
            row = json.loads(line.decode("utf-8"))
            if row["type"] != "assistant":
                continue
            message = row["message"]
            key = (message["id"], row["requestId"])
            usage = message["usage"]
            counts = (usage["input_tokens"], usage["output_tokens"])
        except (ValueError, TypeError, KeyError):
            continue
        if all(isinstance(k, str) and k for k in key) and all(
            type(n) is int and n >= 0 for n in counts
        ):
            yield [*key, *counts]


def totals(rows):
    """The latest of two equally complete copies wins in traversal order."""
    best = {}
    for message, request, inputs, outputs in rows:
        key = (message, request)
        if key not in best or outputs >= best[key][1]:
            best[key] = (inputs, outputs)
    return {
        "requests": len(best),
        "input_tokens": sum(pair[0] for pair in best.values()),
        "output_tokens": sum(pair[1] for pair in best.values()),
    }
