"""The real FileView lifecycle in an isolated, unprivileged Quickshell."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import pwd
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic, sleep, time


def wait_for(probe, failure, seconds=5):
    deadline = monotonic() + seconds
    while monotonic() < deadline:
        if value := probe():
            return value
        sleep(0.03)
    raise AssertionError(failure)


class Desktop:
    def __init__(self, folder):
        self.folder = folder
        self.identity = {}
        self.uid, self.gid = os.getuid(), os.getgid()
        if self.uid == 0:
            person = pwd.getpwnam("desktop")
            self.uid, self.gid = person.pw_uid, person.pw_gid
            self.identity = dict(user=self.uid, group=self.gid, extra_groups=[])
        folder.chmod(0o755)
        for name in ("runtime", "home", "cache", "config", "state"):
            path = folder / name
            path.mkdir(mode=0o700)
            if self.identity:
                os.chown(path, self.uid, self.gid)
        self.store = folder / "state"
        self.log = folder / "shell.log"
        self.env = {
            "PATH": "/usr/bin:/bin", "HOME": str(folder / "home"),
            "XDG_RUNTIME_DIR": str(folder / "runtime"), "XDG_CACHE_HOME": str(folder / "cache"),
            "XDG_CONFIG_HOME": str(folder / "config"), "NOTIFY_STATE": str(self.store),
            "LC_ALL": "C.UTF-8", "QT_QPA_PLATFORM": "offscreen", "QT_QUICK_BACKEND": "software",
        }
        self.process = None
        self.write("live", [])
        self.write("history", [])
        self.write("quiet", {"dnd": False})

    def write(self, name, data):
        file = self.store / (name + ".json")
        file.write_text(json.dumps(data, separators=(",", ":")) + "\n")
        file.chmod(0o600)
        if self.identity:
            os.chown(file, self.uid, self.gid)

    def read(self, name):
        file = self.store / (name + ".json")
        if not file.is_file():
            return None
        return json.loads(file.read_text())

    def start(self):
        with self.log.open("a") as log:
            self.process = subprocess.Popen(
                ["quickshell", "--no-color", "--no-duplicate", "--path", "/app/shell.qml"],
                env=self.env, stdout=log, stderr=subprocess.STDOUT, **self.identity,
            )

        def ready():
            if self.process.poll() is not None:
                raise RuntimeError("Quickshell exited")
            reply = self.command("inspect", check=False)
            return reply.returncode == 0 and json.loads(reply.stdout)["ready"]

        wait_for(ready, "Quickshell IPC did not finish loading all stores")

    def stop(self):
        if not self.process or self.process.poll() is not None:
            return
        self.command("quit", check=False)
        try:
            self.process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait(timeout=3)
            raise AssertionError("Quickshell did not quit cleanly")

    def command(self, *args, check=True):
        return subprocess.run(
            ["quickshell", "ipc", "--path", "/app/shell.qml", "call", "--", "notifications", *args],
            env=self.env, text=True, capture_output=True, check=check, timeout=3, **self.identity,
        )

    def receive(self, key, summary, transient=False):
        data = {"key": key, "summary": summary, "app": "Notes", "ts": time(), "transient": transient}
        self.command("receive", json.dumps(data))

    def inspect(self):
        return json.loads(self.command("inspect").stdout)

    def flush(self):
        self.command("flush")

    def wait_failed(self, since):
        wait_for(lambda: "error" in self.log.read_text()[since:].lower(),
                 "Quickshell never reached the failed write")


@contextmanager
def shell():
    with TemporaryDirectory(prefix="omarchy-notify-") as directory:
        desktop = Desktop(Path(directory))
        try:
            yield desktop
        except Exception:
            if desktop.log.is_file():
                print(desktop.log.read_text()[-3500:], flush=True)
            raise
        finally:
            desktop.stop()
