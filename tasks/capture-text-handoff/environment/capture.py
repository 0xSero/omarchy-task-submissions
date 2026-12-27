"""Shortcut handler. Launch as python capture.py SESSION_DIR."""

import os
import sys
from pathlib import Path

from desktop import call


def run(directory):
    marker = Path(directory) / "capture.busy"
    try:
        ticket = call("freeze")
        region = call("pick", ticket)
        if region is None:
            return 0
        if marker.exists():
            return 0
        marker.touch()
        frame = call("grab", ticket, region)
        call("thaw", ticket)
        marker.unlink()
        text = call("recognize", frame, os.environ.get("OMARCHY_OCR_LANGS", "eng"))
        if not text:
            return 1
        call("copy", text.strip())
        call("notify")
        return 0
    except RuntimeError:
        return 1


if __name__ == "__main__":
    sys.exit(run(sys.argv[1]))
