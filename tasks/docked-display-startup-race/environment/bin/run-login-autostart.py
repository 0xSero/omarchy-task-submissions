#!/usr/local/bin/python3 -I
"""Replay one Hyprland login offline.

Usage: run-login-autostart.py [SIM]      (default: /app/sim/docked)

SIM contains hypr/timeline.json and drm/card*-*/status. Every `exec-once = ...`
in autostart.conf and every `exec_once("...")` in autostart.lua is started at
the same time. The replay ends once everything they started has exited. What
happened is left in SIM/hypr: launched.log, internal.log, notifications.log,
login_started and internal_disabled (present while the laptop panel is off).

Every replay is a new Hyprland instance, but $HOME and $XDG_RUNTIME_DIR (by
default /tmp/login-sim-runtime) are kept from one replay to the next.
"""

import os
import re
import select
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

CONFIG = Path("/app/config/hypr")
SESSION_LIMIT = 30  # seconds
RESULTS = ("launched.log", "internal.log", "notifications.log", "login_started", "internal_disabled")


def conf_commands(text):
    for line in text.splitlines():
        match = re.match(r"\s*exec-once\s*=\s*(.+)", re.sub(r"(^|\s)#.*", "", line))
        if match:
            yield match[1].strip()


def lua_commands(text):
    # Comments are matched first so that commented-out entries are skipped.
    token = re.compile(
        r"""--\[\[.*?\]\]|--[^\n]*|\bexec_once\s*\(?\s*(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)')""",
        re.DOTALL,
    )
    for match in token.finditer(text):
        command = match[1] if match[1] is not None else match[2]
        if command:
            yield re.sub(r"\\(.)", r"\1", command)


def read(name):
    path = CONFIG / name
    return path.read_text() if path.exists() else ""


def main():
    sim = Path(sys.argv[1] if len(sys.argv) > 1 else "/app/sim/docked").resolve()
    hypr = sim / "hypr"
    for name in RESULTS:
        (hypr / name).unlink(missing_ok=True)

    commands = [*conf_commands(read("autostart.conf")), *lua_commands(read("autostart.lua"))]
    runtime = Path(os.environ.get("XDG_RUNTIME_DIR", "/tmp/login-sim-runtime"))
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    env = {
        **os.environ,
        "HYPR_SIM_DIR": str(hypr),
        "DRM_SIM_DIR": str(sim / "drm"),
        "XDG_RUNTIME_DIR": str(runtime),
        "HYPRLAND_INSTANCE_SIGNATURE": uuid.uuid4().hex,  # new for every login
    }
    # Every descendant inherits the write end, so EOF means all have exited.
    done, held = os.pipe()
    started = time.monotonic()
    (hypr / "login_started").write_text(f"{started}\n")
    children = [
        subprocess.Popen(["/bin/sh", "-c", command], env=env, pass_fds=[held],
                         stdin=subprocess.DEVNULL, start_new_session=True)
        for command in commands
    ]
    os.close(held)
    settled = bool(select.select([done], [], [], SESSION_LIMIT)[0])
    elapsed = time.monotonic() - started
    for child in children:
        if not settled:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        child.wait()

    print(f"Started {len(commands)} autostart commands; {'settled' if settled else 'KILLED'} after {elapsed:.1f}s")
    for name in ("launched.log", "internal.log", "notifications.log"):
        path = hypr / name
        lines = path.read_text().splitlines() if path.exists() else []
        print(f"  {name}: {', '.join(lines) or '-'}")
    print(f"  laptop panel: {'off' if (hypr / 'internal_disabled').exists() else 'on'}")
    sys.exit(0 if settled else 1)


if __name__ == "__main__":
    main()
