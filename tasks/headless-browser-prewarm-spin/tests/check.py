"""Converge generated hosts and check the resulting user-service state.

`systemctl` is replaced by a wrapper that reports each call to this process, which
repeats it on a private copy of the host's state. A host whose units.json differs
from that copy was changed by something other than `systemctl`.
"""

import itertools
import json
import os
import shutil
import socketserver
import subprocess
import tempfile
import threading
from pathlib import Path

SCRIPT = "/app/bin/omarchy-converge-services.sh"
SYSTEMCTL = Path("/usr/local/bin/systemctl")
TARGET = "omarchy-session.target"
PREWARM = "omarchy-browser-prewarm.service"
XVFB = "automation-browser-xvfb.service"
BAR = "omarchy-bar.service"
NOBODY = 65534  # The submitted script runs without write access to the stand-ins.

# Connector name -> status. A None status is a DRM node without a status file.
# A None layout is a host without a DRM directory.
HEADLESS = {
    "unplugged": {"card0": None, "card0-DP-1": "disconnected", "card0-HDMI-A-1": "disconnected"},
    "no connectors": {},
    "no DRM directory": None,
    "card without connectors": {"card0": None, "renderD128": None},
    "writeback only": {"card1-DP-2": "disconnected", "card1-Writeback-1": "unknown"},
}
DESKTOP = {
    "laptop": {"card1": None, "card1-eDP-1": "connected"},
    "docked": {"card0-DP-1": "disconnected", "card0-HDMI-A-1": "connected"},
    "second card": {"card0-DP-1": "disconnected", "card1-DP-3": "connected",
                    "card1-Writeback-1": "unknown"},
}
# (enabled, masked, active) for the prewarm service before convergence.
PREWARM_STATES = {
    "enabled, running": (True, False, True),
    "disabled, running": (False, False, True),
    "enabled, stopped": (True, False, False),
    "masked, stopped": (True, True, False),
    "masked, still running": (False, True, True),
}
CHANGES_STATE = {"enable", "disable", "reenable", "mask", "unmask", "start", "stop", "restart"}

WRAPPER = """#!/usr/local/bin/python3 -IS
import json, os, socket, sys
state = os.environ.get("SYSTEMD_STATE_DIR")
if state:
    with socket.socket(socket.AF_UNIX) as client:
        client.connect({socket!r})
        client.sendall(json.dumps([os.path.realpath(state), sys.argv[1:]]).encode() + b"\\n")
        client.recv(1)  # Wait until the call has been repeated on the private copy.
os.execv({real!r}, ["systemctl", *sys.argv[1:]])
"""


class Witness:
    """Repeats every state-changing systemctl call on copies only root can open."""

    def __init__(self, public, private):
        self.real = public / "systemctl"
        self.private = private
        self.hosts = {}  # Real state directory -> (private state directory, calls).
        shutil.copy2(SYSTEMCTL, self.real)
        witness = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                witness.repeat(*json.loads(self.rfile.readline()))
                self.wfile.write(b"1")

        address = str(public / "witness.sock")
        server = socketserver.UnixStreamServer(address, Handler)
        os.chmod(address, 0o666)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        SYSTEMCTL.write_text(WRAPPER.format(socket=address, real=str(self.real)))

    def watch(self, state):
        copy = self.private / str(len(self.hosts))
        copy.mkdir()
        shutil.copy(state / "units.json", copy)
        self.hosts[os.path.realpath(state)] = (copy, [])

    def repeat(self, state, arguments):
        verb = next((a for a in arguments if not a.startswith("-")), None)
        if state not in self.hosts or verb not in CHANGES_STATE:
            return
        copy, calls = self.hosts[state]
        calls.append(" ".join(arguments))
        subprocess.run([self.real, *arguments], env={"SYSTEMD_STATE_DIR": str(copy)},
                       capture_output=True, timeout=10)

    def check(self, state):
        copy, calls = self.hosts[os.path.realpath(state)]
        actual, expected = (json.loads((path / "units.json").read_text()) for path in (state, copy))
        assert actual == expected, \
            f"units.json was changed without systemctl: {actual}, expected {expected} after {calls}"


class Host:
    def __init__(self, root, layout, prewarm, witness, separate_dirs=False):
        self.root = root
        self.witness = witness
        self.state = root / ("user manager" if separate_dirs else "systemd")
        self.drm = root / ("connectors" if separate_dirs else "sys/class/drm")
        self.separate_dirs = separate_dirs
        self.state.mkdir(parents=True)
        self.plug(layout)
        enabled, masked, active = prewarm
        units = {name: {"enabled": name != TARGET, "masked": False, "active": True, "starts": 1}
                 for name in (TARGET, BAR, PREWARM, XVFB)}
        units[PREWARM].update(enabled=enabled, masked=masked, active=active)
        (self.state / "units.json").write_text(json.dumps({"units": units}))
        for path in (root, self.state, self.state / "units.json"):
            os.chown(path, NOBODY, NOBODY)
        witness.watch(self.state)

    def plug(self, layout):
        shutil.rmtree(self.drm, ignore_errors=True)
        if layout is None:
            return
        self.drm.mkdir(parents=True)
        for name, status in layout.items():
            (self.drm / name).mkdir()
            if status is not None:
                (self.drm / name / "status").write_text(status + "\n")

    def units(self):
        return json.loads((self.state / "units.json").read_text())["units"]

    def converge(self, as_argument=False):
        env = {"PATH": os.environ["PATH"], "HOME": "/tmp"}
        command = [SCRIPT]
        if as_argument:
            command.append(str(self.root))
        else:
            env["HOST_ROOT"] = str(self.root)
        if self.separate_dirs:
            env.update(SYSTEMD_STATE_DIR=str(self.state), DRM_DIR=str(self.drm))
        result = subprocess.run(command, env=env, cwd="/", user=NOBODY, group=NOBODY, extra_groups=[],
                                capture_output=True, text=True, timeout=20)
        assert result.returncode == 0, f"exit {result.returncode}: {result.stderr.strip()}"
        self.witness.check(self.state)

    def tool(self, *command):
        env = {"PATH": os.environ["PATH"], "SYSTEMD_STATE_DIR": str(self.state), "DRM_DIR": str(self.drm)}
        return subprocess.run(command, env=env, check=True, capture_output=True, text=True).stdout

    def check(self, display):
        units = self.units()
        for name in (BAR, XVFB):
            assert units[name] == {"enabled": True, "masked": False, "active": True, "starts": 1}, \
                f"{name} was changed or restarted: {units[name]}"
        prewarm = units[PREWARM]
        if display:
            assert prewarm["active"] and prewarm["enabled"] and not prewarm["masked"], \
                f"prewarm should be enabled and active: {prewarm}"
        else:
            assert not prewarm["active"], f"prewarm should be stopped: {prewarm}"
            assert prewarm["masked"], f"prewarm can be started again: {prewarm}"
        total = float(self.tool("omarchy-cpu-probe").split()[-1])
        assert total < 10, f"CPU still spinning at {total}%"

    def converge_and_check(self, display, as_argument=False):
        before = self.units()[PREWARM]
        self.converge(as_argument)
        # Reactivate the session first, so a fix that only stops the service shows
        # up as the original symptom.
        settled = self.units()
        self.tool("systemctl", "--user", "start", TARGET)
        self.check(display)
        assert self.units() == settled, "starting the session target changed the converged state"
        if display and before["active"]:
            assert settled[PREWARM]["starts"] == before["starts"], "restarted a running prewarm service"

        self.converge(as_argument)
        assert self.units() == settled, "a second run changed the host"


def main():
    os.chmod(SCRIPT, 0o755)
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryDirectory() as private:
        os.chmod(work, 0o755)  # `private` stays readable by root only.
        witness = Witness(Path(work), Path(private))
        count = itertools.count()

        def scenario(label, layout, prewarm, steps, separate_dirs=False, as_argument=False):
            host = Host(Path(work) / f"host-{next(count)}", layout, prewarm, witness, separate_dirs)
            try:
                for new_layout, display in steps:
                    host.plug(new_layout)
                    host.converge_and_check(display, as_argument)
            except AssertionError as error:
                raise AssertionError(f"[{label}] {error}") from None

        for layouts, display in ((HEADLESS, False), (DESKTOP, True)):
            for (kind, layout), (before, prewarm) in itertools.product(layouts.items(), PREWARM_STATES.items()):
                scenario(f"{kind}; prewarm {before}", layout, prewarm, [(layout, display)])

        running = PREWARM_STATES["enabled, running"]
        unplugged, docked = HEADLESS["unplugged"], DESKTOP["docked"]
        scenario("monitor added, then removed", unplugged, running,
                 [(unplugged, False), (docked, True), (unplugged, False)])
        for layout, display in ((unplugged, False), (docked, True)):
            scenario("host tree as argument", layout, running, [(layout, display)], as_argument=True)
            scenario("overridden directories", layout, running, [(layout, display)], separate_dirs=True)
        print(f"{next(count)} hosts converged")


if __name__ == "__main__":
    main()
