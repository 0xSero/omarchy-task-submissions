"""Replay logins against the repaired config and check what each one did.

The config runs as an unprivileged user. Its `hyprctl`, `notify-send` and so on
are replaced here by wrappers that only forward the call to this process, which
runs the real stand-in against a root-only witness directory. The config can
therefore neither read the schedule nor edit the record of what it did.
"""

import json
import os
import random
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

RUNNER = "/app/bin/run-login-autostart.py"
CONFIG = Path("/app/config/hypr")
BIN = Path("/usr/local/bin")
APPS = ["hypridle", "swayosd-server", "waybar"]
WITNESSED = ["hyprctl", "notify-send", "omarchy-hyprland-monitor-internal", *APPS]
USER = 65534  # nobody
PORTS = ["DP-1", "DP-2", "DP-3", "HDMI-A-1"]
PROMPT = 0.5  # seconds, undocked
GIVE_UP = 10.5  # the 10 seconds in the instruction, plus process start-up

WRAPPER = """#!/usr/local/bin/python3 -I
import json, os, socket, sys
with socket.socket(socket.AF_UNIX) as s:
    s.connect({socket!r})
    s.sendall(json.dumps([os.path.basename(sys.argv[0]), *sys.argv[1:]]).encode() + b"\\n")
    code, out, err = json.loads(s.makefile().read())
sys.stdout.write(out)
sys.stderr.write(err)
sys.exit(code)
"""

private = Path(tempfile.mkdtemp())  # mode 0700, owned by root
public = Path(tempfile.mkdtemp())
public.chmod(0o755)
witness = None  # directory of the login being replayed


class Forward(socketserver.StreamRequestHandler):
    def handle(self):
        name, *args = json.loads(self.rfile.readline())
        if name not in WITNESSED:
            return
        run = subprocess.run([private / "bin" / name, *args], capture_output=True, text=True,
                             env={"PATH": os.environ["PATH"], "HYPR_SIM_DIR": str(witness)})
        self.wfile.write(json.dumps([run.returncode, run.stdout, run.stderr]).encode())


class Server(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True
    request_queue_size = 64


def install_wrappers():
    (private / "bin").mkdir()
    socket = public / "socket"
    for name in WITNESSED:
        shutil.copy(BIN / name, private / "bin" / name)
    for name in WITNESSED:
        (BIN / name).unlink()
        (BIN / name).write_text(WRAPPER.format(socket=str(socket)))
        (BIN / name).chmod(0o755)
    server = Server(str(socket), Forward)
    socket.chmod(0o777)
    threading.Thread(target=server.serve_forever, daemon=True).start()


def share_config():
    """Give the unprivileged user the access the files' owner has."""
    for path in (CONFIG / "autostart.conf", CONFIG / "autostart.lua",
                 CONFIG / "scripts/disable-internal-on-external.sh"):
        if path.is_file():
            owner = path.stat().st_mode >> 6 & 7
            path.chmod(owner << 6 | owner << 3 | owner)


def user_dir(path):
    path.mkdir(mode=0o700)
    os.chown(path, USER, USER)
    return path


def output(name, id, after=0.0, disabled=False):
    return {"id": id, "name": name, "description": name, "width": 1920, "height": 1080,
            "disabled": disabled, "activate_after_sec": after}


class Login:
    count = 0

    def __init__(self, label, external=None, connected=None):
        global witness
        self.label = label
        Login.count += 1
        witness = private / f"login-{Login.count}"
        witness.mkdir()
        outputs = [output("eDP-1", 0), *([external] if external else [])]
        (witness / "timeline.json").write_text(json.dumps({"outputs": outputs}))

        sim = public / f"login-{Login.count}"
        sim.mkdir()
        user_dir(sim / "hypr")
        for port in ("eDP-1", *PORTS):
            status = sim / "drm" / f"card1-{port}" / "status"
            status.parent.mkdir(parents=True)
            status.write_text("connected\n" if port in ("eDP-1", connected) else "disconnected\n")

        started = time.monotonic()
        (witness / "login_started").write_text(str(started))
        # HOME and XDG_RUNTIME_DIR are shared by every login.
        run = subprocess.run([RUNNER, str(sim)], capture_output=True, text=True, cwd=HOME,
                             user=USER, group=USER, extra_groups=[],
                             env={"PATH": os.environ["PATH"], "HOME": str(HOME), "XDG_RUNTIME_DIR": str(RUNTIME)})
        self.elapsed = time.monotonic() - started

        self.internal = self.lines("internal.log")
        toasts = self.lines("notifications.log")
        launched = sorted(self.lines("launched.log"))
        self.panel_off = (witness / "internal_disabled").exists()

        print(f"{label}: {self.elapsed:.2f}s, internal={self.internal}, toasts={toasts}", flush=True)
        self.expect(run.returncode == 0, f"login did not settle: {run.stdout}{run.stderr}")
        self.expect(not toasts, f"unexpected toasts {toasts}")
        self.expect(launched == APPS, f"expected {APPS} once each, got {launched}")
        self.expect(self.elapsed <= GIVE_UP, f"still busy after {self.elapsed:.1f}s")

    def lines(self, name):
        path = witness / name
        return path.read_text().splitlines() if path.exists() else []

    def expect(self, condition, message):
        if not condition:
            sys.exit(f"\nFAILED\n{self.label}: {message}")

    def panel_switched_off_once(self):
        self.expect(self.internal == ["off ok"], f"expected one successful switch-off, got {self.internal}")
        self.expect(self.panel_off, "laptop panel is still on")

    def panel_untouched(self):
        self.expect(not self.internal, f"tried to switch the laptop panel: {self.internal}")
        self.expect(not self.panel_off, "laptop panel is off")


def docked(port, after, note=""):
    Login(f"docked, {port} active after {after}s{note}", output(port, 1, after), port).panel_switched_off_once()


install_wrappers()
share_config()
HOME = user_dir(public / "home")
RUNTIME = user_dir(public / "runtime")
rng = random.Random(4)  # fixed, so that every run replays the same logins

# 1. Two logins in a row: whatever the first leaves behind must not affect the second.
port = rng.choice(PORTS)
docked(port, 0.8)
docked(port, 0.8, ", next login")

# 2. Hyprland activates the monitor at once, soon, or late, on varying ports.
delays = [0, 0.4, 1.4, round(rng.uniform(3.5, 4.5), 1)]
rng.shuffle(delays)
for port, after in zip(rng.sample(PORTS, len(delays)), delays):
    docked(port, after)

# 3. Nothing plugged in: no waiting. The fastest of three logins is the one
#    least affected by a busy machine.
logins = [Login("undocked") for _ in range(3)]
for login in logins:
    login.panel_untouched()
fastest = min(logins, key=lambda login: login.elapsed)
fastest.expect(fastest.elapsed < PROMPT, f"held up the login for {fastest.elapsed:.2f}s")

# 4. Plugged in, but never usable.
port = rng.choice(PORTS)
Login("only FALLBACK appears", output("FALLBACK", 1), port).panel_untouched()
Login(f"{port} stays disabled", output(port, 1, disabled=True), port).panel_untouched()

# 5. A login that gave up must not affect the next one either.
docked(port, 0.4, ", after giving up")

print(f"All {Login.count} logins behaved")
