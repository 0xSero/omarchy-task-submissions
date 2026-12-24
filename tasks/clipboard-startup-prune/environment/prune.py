"""A detached job. stdin carries the rows retired at an earlier commit."""

import json
import sys
from pathlib import Path


def prune(root, entries):
    images = root / "clipboard-images"
    for entry in entries:
        path = Path(entry["path"])
        if path.parent != images or path.suffix != ".png":
            continue
        if path.is_file() and not path.is_symlink():
            path.unlink(missing_ok=True)


if __name__ == "__main__":
    prune(Path(sys.argv[1]), json.load(sys.stdin))
