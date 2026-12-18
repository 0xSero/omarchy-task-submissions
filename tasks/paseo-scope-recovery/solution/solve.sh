#!/bin/bash
set -eu
cat > /app/recovery.timer <<'END_FILE'
[Unit]
Description=Paseo recovery
PartOf=graphical-session.target

[Timer]
OnActiveSec=15s
OnUnitInactiveSec=15s

[Install]
WantedBy=graphical-session.target
END_FILE
cat > /app/recovery.service <<'END_FILE'
[Unit]
Description=Paseo recovery
PartOf=graphical-session.target
After=graphical-session.target
Requisite=graphical-session.target

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /app/recover.py
END_FILE
cat > /app/recover.py <<'END_FILE'
import json
import os
import re
import sys


def observe(delay=None):
    if delay:
        print("wait", delay, flush=True)
    line = sys.stdin.readline()
    if not line:
        sys.exit(0)
    s = json.loads(line)
    if not s["active"] or not any(s["env"].get(k) for k in ("DISPLAY", "WAYLAND_DISPLAY")):
        sys.exit(0)
    s["processes"] = [p for p in s["processes"]
                      if p["uid"] == s["uid"] and p["state"] != "Z"]
    return s


def desktop(p):
    path = "/usr/lib/paseo/packages/desktop"
    return (re.fullmatch(r"electron[0-9]*", os.path.basename(p["exe"]))
            and any(arg in (path, path + "/") for arg in p["args"])
            and not any(arg.startswith("--type=") for arg in p["args"]))


def daemon(s):
    return s["health"] or s["service"] or any(
        p["name"] in ("Paseo Supervisor", "Paseo Daemon") for p in s["processes"])


current = observe()
if not any(map(desktop, current["processes"])):
    current = observe(5)
    if not any(map(desktop, current["processes"])):
        print("launch desktop", flush=True)
if not daemon(current) and not daemon(observe(20)):
    print("launch daemon")
END_FILE
