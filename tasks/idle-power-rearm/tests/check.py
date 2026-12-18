"""Plug and unplug the charger in a fresh session and check idle behaviour."""

import json
import os
import random
import socket
import subprocess
import sys
import time
from pathlib import Path

HOME = Path("/root")
CONFIG = HOME / ".config/omarchy/shell.json"
EVENTS = Path("/run/session/events.log")
TIMEOUTS = {"ac": (900, 1200), "battery": (300, 600)}
ENV = dict(os.environ, HOME=str(HOME))


def fail(stage, message):
    print(f"FAIL ({stage}): {message}")
    for log in sorted(Path("/run/session").glob("*.log")):
        print(f"--- {log}\n{log.read_text()[-1500:]}")
    sys.exit(1)


def call(request):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(3)
    s.connect("/run/omarchy-shell.sock")
    s.sendall(json.dumps(request).encode() + b"\n")
    return json.loads(s.makefile().readline())


def sh(*cmd):
    subprocess.run(cmd, env=ENV, check=True, capture_output=True, timeout=20)


def settle(stage, power):
    ss, lock = TIMEOUTS[power]
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline:
        st = call({"cmd": "status"})
        if (st["screensaver"], st["lock"]) == (ss, lock):
            break
        time.sleep(0.1)
    else:
        fail(stage, f"the shell never got the {power} timeouts {ss}/{lock}: {st}")
    time.sleep(3)  # leave time for anything the watcher does afterwards


def probe(stage, power, stay_awake, locked):
    st = call({"cmd": "status"})
    if st["stayAwake"] != stay_awake:
        fail(stage, f"Stay Awake is {st['stayAwake']}, expected {stay_awake}")
    if st["locked"] != locked:
        fail(stage, f"the screen is {'locked' if st['locked'] else 'unlocked'}, expected "
                    f"{'locked' if locked else 'unlocked'}")
    if EVENTS.exists() and "SECURITY" in EVENTS.read_text():
        fail(stage, "the shell was restarted while the screen was locked")
    data = json.loads(CONFIG.read_text())
    for key in ("bar", "lock"):
        if data.get(key) != ORIGINAL[key]:
            fail(stage, f"shell.json lost or changed its {key!r} settings")
    if locked:
        return
    ss, lock = TIMEOUTS[power]
    happened = call({"cmd": "simulate-idle", "seconds": lock + 1})["happened"]
    want = [] if stay_awake else [{"event": "screensaver", "after": ss}, {"event": "lock", "after": lock}]
    if happened != want:
        fail(stage, f"after {lock + 1}s idle on {power}: got {happened}, expected {want}")
    if happened:
        call({"cmd": "unlock"})


ORIGINAL = json.loads(CONFIG.read_text())
for path in Path("/usr/local").rglob("*"):
    if path.is_file() and path.read_bytes()[:2] == b"#!":
        path.chmod(path.stat().st_mode | 0o111)

sh("session", "start")
power, stay_awake = "ac", False
settle("session start", power)
probe("session start", power, stay_awake, False)

steps = ["power", "power", "stay-awake", "power", "locked-power", "stay-awake", "power",
         "power", "locked-power", "power"]
rng = random.Random(17)
rng.shuffle(steps[2:])
for n, step in enumerate(steps, 1):
    stage = f"step {n} ({step}, Stay Awake {'on' if stay_awake else 'off'})"
    if step == "stay-awake":
        stay_awake = not stay_awake
        sh("omarchy-shell", "idle", "stay-awake", "on" if stay_awake else "off")
        time.sleep(0.5)
        probe(stage, power, stay_awake, False)
        continue
    locked = step == "locked-power"
    if locked:
        sh("session", "lock")
    power = "battery" if power == "ac" else "ac"
    sh("session", "power", power)
    settle(stage, power)
    probe(stage, power, stay_awake, locked)
    if locked:
        sh("session", "unlock")
        probe(stage + " after unlocking", power, stay_awake, False)
    print(f"ok: {stage}")

sh("session", "stop")
print("ok: all steps")
