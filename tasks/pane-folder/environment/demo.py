"""A local replay. The names and paths in this example are synthetic."""

import json
from copy import deepcopy

from ticket import capture, dispatch

home = "/home/ada"
live = home + "/Book covers [2026]/Café #3"
drafts = home + "/Drafts"
shell = home + "/Projects"
notes = home + "/Notes"


def pane(socket, path):
    return {
        "socket": socket,
        "session": "$0",
        "path": path,
        "window_active": 1,
        "pane_active": 1,
        "dead": 0,
    }


if __name__ == "__main__":
    desktop = {
        "home": home,
        "focus": "73",
        "directories": [home, shell, live, drafts, notes],
        "windows": {
            "73": {"app": "terminal", "tty": "/dev/pts/2", "foreground": 546, "cwd": shell},
            "85": {"app": "folio", "cwd": notes},
        },
        "clients": [{"tty": "/dev/pts/2", "pid": 546, "session": "$0", "socket": "/run/work"}],
        "panes": [pane("/run/personal", drafts), pane("/run/work", live)],
    }
    order = json.loads(json.dumps(capture(desktop, {"kind": "files"})))
    later = deepcopy(desktop)
    later["focus"] = "85"
    for label, snapshot in [("Immediate", desktop), ("Focus moved", later)]:
        print(label, dispatch(order, snapshot))
    print("Expected both times", ["omarchy-launch-app", "--", "folio", live])
