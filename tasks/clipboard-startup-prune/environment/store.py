"""Headless stand-ins for clipboard capture, FileView and detached cleanup."""

import fcntl
import hashlib
import json
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def locked(images):
    with (images / ".lock").open("a+b") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def replace(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    os.replace(tmp.name, path)


def image_generation(path):
    """Synthetic PNGs carry an eight-byte capture number before the payload."""
    with path.open("rb") as image:
        header = image.read(8)
    return int.from_bytes(header, "big") if len(header) == 8 else None


class Store:
    def __init__(self, root):
        self.images = Path(root) / "clipboard-images"
        self.images.mkdir(mode=0o700, exist_ok=True)
        self.history = Path(root) / "clipboard-history.json"
        self.writes = []
        self.jobs = []

    def capture(self, data):
        with locked(self.images):
            return self.capture_locked(data)

    def capture_locked(self, data):
        """The caller holds .lock. Each capture installs a fresh file."""
        # Clearing just the image cache must not reset the sequence.
        counter = self.images.parent / ".clipboard-gen"
        gen = int(counter.read_text()) + 1 if counter.exists() else 1
        counter.write_text(str(gen))
        path = self.images / (hashlib.sha256(data).hexdigest() + ".png")
        replace(path, gen.to_bytes(8, "big") + data)
        return {"type": "image", "path": str(path), "mime": "image/png",
                "inode": str(path.stat().st_ino), "gen": gen}

    def save(self, rows):
        raw = json.dumps(rows, ensure_ascii=False).encode()
        with locked(self.images):
            replace(self.history, raw)
        self.writes.append(json.loads(raw))

    def defer(self, entries):
        """Queue an independent prune process with a snapshot of retired rows."""
        self.jobs.append(json.dumps(entries))
