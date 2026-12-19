"""Shared state for the compositor stand-ins.

$HYPR_SIM_DIR/timeline.json holds {"outputs": [monitor, ...]}. Hyprland starts
reporting a monitor `activate_after_sec` seconds after the login began. With no
login on record, every monitor has had time to come up.
"""

import fcntl
import json
import math
import os
import time
from contextlib import contextmanager
from pathlib import Path

INTERNAL_PREFIXES = ("eDP", "LVDS", "DSI")
SIM = Path(os.environ.get("HYPR_SIM_DIR", "/app/sim/docked/hypr"))


@contextmanager
def locked():
    with open(SIM / ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def log(name, line):
    with open(SIM / name, "a") as out:
        out.write(line + "\n")


def since_login():
    try:
        return time.monotonic() - float((SIM / "login_started").read_text())
    except FileNotFoundError:
        return math.inf


def monitors():
    """Every output Hyprland knows about by now, including disabled ones."""
    elapsed = since_login()
    outputs = json.loads((SIM / "timeline.json").read_text())["outputs"]
    current = [m for m in outputs if m.pop("activate_after_sec") <= elapsed]
    if (SIM / "internal_disabled").exists():
        for monitor in current:
            if monitor["name"].startswith(INTERNAL_PREFIXES):
                monitor["disabled"] = True
    return current
