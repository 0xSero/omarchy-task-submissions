"""Verify the repaired Hyprland config by replaying it in the offline simulator.

The simulator (/app/hypr-sim, from the pristine image) loads
~/.config/hypr/hyprland.lua the way Hyprland does: Omarchy's stock defaults
from /usr/share/omarchy first, then the personal files. Every key is pressed
once and twice and every swipe is performed; the recorded effects must match
the intended setup in expected.json.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

EXPECTED = json.loads((Path(__file__).parent / "expected.json").read_text())

env = dict(os.environ, HOME="/home/demo", OMARCHY_PATH="/usr/share/omarchy")
run = subprocess.run(["lua5.4", "/app/hypr-sim", "--json"], env=env,
                     capture_output=True, text=True, timeout=30)
if run.returncode != 0:
    sys.exit(f"hypr-sim failed: {run.stderr.strip()}")
state = json.loads(run.stdout.strip().splitlines()[-1])

failures = []


def fail(msg):
    failures.append(msg)


# 1. The config must load cleanly (no overshadowed gestures, no Lua errors).
for err in state["errors"]:
    fail(f"config error: {err}")

keys = state["keys"]

# 2. Headline symptoms, checked first for readable output.
headline = {
    "SUPER + SHIFT + T": "Typora only, not Activity as well",
    "SUPER + ALT + RETURN": "one Tmux, not two",
    "ALT + TAB": "intentional two-action stock bind (cycle + raise)",
    "ALT + SHIFT + TAB": "intentional two-action stock bind",
    "SUPER + MOUSE:272": "Super+drag still moves, Super+double-click still pops",
}
for key, why in headline.items():
    want = EXPECTED["keys"][key]
    got = keys.get(key)
    if got is None:
        fail(f"{key}: no longer bound ({why})")
    elif got["press"] != want["press"] or got["double"] != want["double"]:
        fail(f"{key}: {why}; got {got['double'] if key == 'SUPER + MOUSE:272' else got['press']}")

# 3. Every key (stock and personal) does exactly what the intended setup does,
#    with the same number of actions.
for key, want in sorted(EXPECTED["keys"].items()):
    got = keys.get(key)
    if got is None:
        fail(f"{key}: missing")
        continue
    if len(got["descriptions"]) != want["binds"]:
        fail(f"{key}: {len(got['descriptions'])} actions bound, expected {want['binds']}")
    if got["press"] != want["press"]:
        fail(f"{key}: press does {got['press']}, expected {want['press']}")
    elif got["double"] != want["double"]:
        fail(f"{key}: double press does {got['double']}, expected {want['double']}")

# Extra keys are allowed (e.g. moving Activity elsewhere) but must not stack actions.
for key, got in keys.items():
    if key not in EXPECTED["keys"] and len(got["descriptions"]) > 1:
        fail(f"{key}: new key with {len(got['descriptions'])} actions")

# 4. Gestures: personal 3-finger up/down win, the other stock gestures survive.
for gesture, want in sorted(EXPECTED["gestures"].items()):
    got = state["gestures"].get(gesture)
    if got != want:
        fail(f"swipe {gesture}: does {got}, expected {want}")

# 5. Stock defaults stay owned by Omarchy: nothing may switch them off wholesale.
#    (Covered by 3 and 4: stock keys such as SUPER + RETURN and the 4-finger
#    gestures must still be live.)

if failures:
    print(f"{len(failures)} problem(s):")
    for f in failures[:40]:
        print("  -", f)
    sys.exit(1)
print("all checks passed")
