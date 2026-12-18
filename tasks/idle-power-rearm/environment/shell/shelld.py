"""Stand-in for the Omarchy shell's idle service (a Quickshell process).

It reproduces one upstream Quickshell behaviour: an IdleMonitor whose timeout
is changed while it is running never reports idle again. The shell reloads
~/.config/omarchy/shell.json shortly after it changes (hot reload) and passes
the new screensaver timeout to the running monitor.
"""

import json
import os
import selectors
import socket
import time
from pathlib import Path

HOME = Path(os.environ.get("HOME", "/root"))
CONFIG = HOME / ".config/omarchy/shell.json"
STAY_AWAKE = HOME / ".local/state/omarchy/indicators/stay-awake"
SOCKET = Path("/run/omarchy-shell.sock")
EVENTS = Path("/run/session/events.log")
RELOAD_DELAY = 0.6


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


class Monitor:
    def __init__(self, timeout):
        self.timeout = timeout
        self.alive = True

    def set_timeout(self, timeout):
        if timeout != self.timeout:
            self.timeout = timeout
            self.alive = False  # Quickshell IdleMonitor: never fires again


class Shell:
    def __init__(self):
        self.config = self.read_config()
        self.loaded_text = CONFIG.read_text() if CONFIG.exists() else ""
        self.stay_awake = STAY_AWAKE.exists()
        self.enabled = not self.stay_awake
        self.monitor = Monitor(self.screensaver) if self.enabled else None
        self.locked = False
        self.pending_reload = None
        self.last_event, self.last_event_at = "shell started", now()

    @staticmethod
    def read_config():
        try:
            data = json.loads(CONFIG.read_text())
            idle = data.get("idle", {})
            return {"screensaver": int(idle.get("screensaver", 300)), "lock": int(idle.get("lock", 600))}
        except (OSError, ValueError):
            return None

    @property
    def screensaver(self):
        return self.config["screensaver"]

    def poll_config(self):
        text = CONFIG.read_text() if CONFIG.exists() else ""
        if text != self.loaded_text and self.pending_reload is None:
            self.pending_reload = time.monotonic() + RELOAD_DELAY
        if self.pending_reload and time.monotonic() >= self.pending_reload:
            self.pending_reload = None
            config = self.read_config()
            self.loaded_text = text
            if config is None:
                self.event("config: invalid shell.json ignored")
                return
            self.config = config
            if self.monitor:
                self.monitor.set_timeout(self.screensaver)
            self.event("config: reloaded")

    def event(self, text):
        self.last_event, self.last_event_at = text, now()

    def set_stay_awake(self, on):
        self.stay_awake = on
        if on:
            STAY_AWAKE.parent.mkdir(parents=True, exist_ok=True)
            STAY_AWAKE.write_text("1\n")
            self.enabled, self.monitor = False, None
        else:
            STAY_AWAKE.unlink(missing_ok=True)
            self.enable()

    def enable(self):
        if self.stay_awake:
            self.stay_awake = False
            STAY_AWAKE.unlink(missing_ok=True)
        if not self.enabled:
            self.enabled = True
            self.monitor = Monitor(self.screensaver)
        self.event("idle: enabled")

    def disable(self):
        self.enabled, self.monitor = False, None
        self.event("idle: disabled")

    def status(self):
        return {"enabled": self.enabled, "stayAwake": self.stay_awake, "idle": False,
                "screensaver": self.config["screensaver"], "lock": self.config["lock"],
                "locked": self.locked, "lastEvent": self.last_event, "lastEventAt": self.last_event_at}

    def simulate_idle(self, seconds):
        happened = []
        m = self.monitor
        if self.enabled and m and m.alive and not self.stay_awake:
            if seconds >= m.timeout:
                happened.append({"event": "screensaver", "after": m.timeout})
            if seconds >= self.config["lock"]:
                happened.append({"event": "lock", "after": self.config["lock"]})
                self.locked = True
        self.event(f"idle-monitor: user idle {seconds}s")
        return happened

    def handle(self, request):
        cmd = request.get("cmd")
        if cmd == "status":
            return self.status()
        if cmd == "enable":
            self.enable()
        elif cmd == "disable":
            self.disable()
        elif cmd == "stay-awake":
            self.set_stay_awake(bool(request.get("on")))
        elif cmd == "simulate-idle":
            return {"happened": self.simulate_idle(int(request["seconds"]))}
        elif cmd == "lock":
            self.locked = True
        elif cmd == "unlock":
            self.locked = False
        else:
            return {"error": f"unknown command {cmd}"}
        return {"ok": True}


def main():
    shell = Shell()
    SOCKET.unlink(missing_ok=True)
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(SOCKET))
    server.listen()
    server.setblocking(False)
    sel = selectors.DefaultSelector()
    sel.register(server, selectors.EVENT_READ)
    while True:
        for _key, _ in sel.select(timeout=0.05):
            conn, _ = server.accept()
            conn.settimeout(2)
            with conn:
                data = b""
                while not data.endswith(b"\n"):
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    data += chunk
                try:
                    reply = shell.handle(json.loads(data or b"{}"))
                except Exception as error:  # keep the shell alive
                    reply = {"error": str(error)}
                conn.sendall(json.dumps(reply).encode() + b"\n")
        shell.poll_config()


if __name__ == "__main__":
    main()
