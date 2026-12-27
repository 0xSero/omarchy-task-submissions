#!/bin/bash
set -eu
cat > /app/capture.py <<'PY'
"""Serialize each desktop's shortcut without leaving the screen frozen during OCR."""

import fcntl
import os
from pathlib import Path
import sys

from desktop import call


def capture():
    ticket = call("freeze")
    try:
        region = call("pick", ticket)
        if region is None:
            return 0
        frame = call("grab", ticket, region)
    finally:
        call("thaw", ticket)

    language = os.environ.get("OMARCHY_OCR_LANGS", "eng")
    text = call("recognize", frame, language).rstrip("\n")
    if not text.strip() or not call("copy", text):
        return 1
    try:
        call("notify")
    except RuntimeError:
        pass  # Clipboard ownership has already changed.
    return 0


def main(directory):
    # Keep the inode stable across owners. Closing the descriptor releases
    # the kernel lock even after an abnormal exit.
    with (Path(directory) / "capture.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        try:
            return capture()
        except RuntimeError:
            return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
PY
