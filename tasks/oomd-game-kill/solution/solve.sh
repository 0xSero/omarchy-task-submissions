#!/bin/bash
set -eu
cat > /app/bin/oomd-triage <<'PY'
#!/usr/bin/env python3
"""Say what killed the game from a saved troubleshooting bundle."""
import os
import re
import sys

KILL_RE = re.compile(r"(?:^|\s)([A-Za-z0-9@_.:+-]+\.scope): systemd-oomd killed \d+ process\(es\) in this unit")
MARK_RE = re.compile(r"Marked (\S+) for killing due to memory used")
OOM_RE = re.compile(r"Out of memory: Killed process \d+ \(([^)]+)\)")
NAME_RE = re.compile(r"^[A-Za-z0-9._+-]+$")


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return ""


def main():
    bundle = sys.argv[1] if len(sys.argv) > 1 else os.environ.get("BUNDLE", ".")

    killed = OOM_RE.findall(read(os.path.join(bundle, "kernel.log")))
    if killed:
        name = killed[-1]
        print("kernel " + (name if NAME_RE.match(name) else "unknown"))
        return

    lines = read(os.path.join(bundle, "journal.txt")).splitlines()
    units = [m.group(1) for m in (KILL_RE.search(line) for line in lines) if m]
    if units:
        unit = units[-1]
        reason = "memory"
        for line in lines:
            marked = MARK_RE.search(line)
            if marked and os.path.basename(marked.group(1)) == unit:
                reason = "memory+swap" if "swap used" in line else "memory"
        print("oomd " + unit + " " + reason)
        return

    print("ok")


if __name__ == "__main__":
    main()
PY
chmod 755 /app/bin/oomd-triage
