"""Headless desktop and stand-in for PipeWire's CLI endpoints."""
from contextlib import contextmanager
import copy
import json
import os
from pathlib import Path
import pwd
from queue import Queue
import socketserver
import subprocess
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from time import monotonic, sleep


APP = Path("/app")
SINK_LIST = ("pactl", "--format=json", "list", "sinks")
SINK_LIST_COMMANDS = {
    SINK_LIST, ("pactl", "-f", "json", "list", "sinks"),
    ("pactl", "list", "sinks", "--format=json"),
    ("pactl", "list", "sinks", "-f", "json"),
    ("pactl", "list", "sinks"),
}


def wait_for(probe, label, seconds=5):
    deadline = monotonic() + seconds
    while True:
        result = probe()
        if result:
            return result
        if monotonic() >= deadline:
            raise AssertionError(label)
        sleep(0.025)


class AudioDaemon(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, path):
        super().__init__(str(path), AudioRequest)
        path.chmod(0o666)
        self.lock = Lock()
        self.sinks = []
        self.default = ""
        self.target = ""
        self.levels = {}
        self.mutes = {}
        self.microphone = (0.4, False)
        self.available = True
        self.subscribers = set()
        self.calls = []
        self.max_subscribers = 0
        self.hold_snapshot = None
        self.malformed = False

    def emit(self, kind, number=42):
        with self.lock:
            for subscriber in self.subscribers:
                subscriber.put(f"Event 'change' on {kind} #{number}\n")

    def disconnect(self):
        with self.lock:
            self.available = False
            for subscriber in self.subscribers:
                subscriber.put(None)

    def change_port(self, sink, port, event="sink"):
        with self.lock:
            selected = next(item for item in self.sinks if item and item["name"] == sink)
            selected["active_port"] = port
        self.emit(event)

    def count(self, command):
        with self.lock:
            return self.calls.count(command)

    def snapshot_count(self):
        with self.lock:
            return sum(command in SINK_LIST_COMMANDS for command in self.calls)

    def result(self, command):
        tool, *args = command

        if tool == "wpctl" and len(args) == 2 and args[0] == "get-volume":
            level, muted = self.microphone
            return 0, f"Volume: {level:.2f}" + (" [MUTED]\n" if muted else "\n")

        if command in SINK_LIST_COMMANDS:
            with self.lock:
                snapshot = copy.deepcopy(self.sinks)
                gate = self.hold_snapshot
                self.hold_snapshot = None
                malformed = self.malformed
            if gate:
                started, release = gate
                started.set()
                if not release.wait(6):
                    return 1, ""
            if not self.available:
                return 1, ""
            if malformed:
                return 0, "broken payload\n"
            if args == ["list", "sinks"]:
                return 0, self.text_sinks(snapshot)
            return 0, json.dumps(snapshot) + "\n"

        if tool == "pactl" and self.available:
            return self.pactl(args)
        return 1, ""

    @staticmethod
    def text_sinks(sinks):
        lines = []
        for index, sink in enumerate(sink for sink in sinks if sink):
            lines.extend([f"Sink #{index}", f"\tName: {sink['name']}"])
            if sink.get("ports"):
                lines.append("\tPorts:")
                for port in sink["ports"]:
                    if port:
                        lines.append(
                            f"\t\t{port['name']}: {port.get('description', '')}"
                            f" (type: {port.get('type', 'Unknown')}, priority: 0, available)"
                        )
            if sink.get("active_port"):
                lines.append(f"\tActive Port: {sink['active_port']}")
        return "\n".join(lines) + "\n"

    def pactl(self, args):
        if args == ["get-default-sink"]:
            return 0, self.default + "\n"
        if args == ["get-volume-target"]:
            return 0, self.target + "\n"
        if len(args) < 2 or args[1] not in self.levels:
            return 1, ""

        verb, sink, *values = args
        if verb == "get-sink-volume":
            levels = self.levels[sink]
            names = ("front-left", "front-right")
            formatted = [f"{name}: {raw} / {round(raw * 100 / 65536)}%"
                         for name, raw in zip(names, levels, strict=True)]
            return 0, "Volume: " + ", ".join(formatted) + "\n"
        if verb == "get-sink-mute":
            return 0, "Mute: " + ("yes\n" if self.mutes.get(sink) else "no\n")
        if verb == "set-sink-volume":
            if len(values) == 1 and values[0].endswith("%"):
                self.levels[sink] = [int(values[0][:-1]) * 65536 // 100] * 2
            else:
                self.levels[sink] = [int(raw) for raw in values]
            self.emit("sink")
            return 0, ""
        if verb == "set-sink-mute":
            value, = values
            self.mutes[sink] = not self.mutes.get(sink, False) if value == "toggle" else value == "1"
            self.emit("sink")
            return 0, ""
        return 1, ""


class AudioRequest(socketserver.StreamRequestHandler):
    def handle(self):
        try:
            command = tuple(json.loads(self.rfile.readline()))
            if not command or not all(isinstance(arg, str) for arg in command):
                return
            with self.server.lock:
                self.server.calls.append(command)
            if command == ("pactl", "subscribe"):
                self.subscribe()
            else:
                self.reply(*self.server.result(command))
        except (BrokenPipeError, ConnectionResetError, ValueError):
            return

    def reply(self, code, text):
        self.wfile.write((json.dumps((code, text)) + "\n").encode())

    def subscribe(self):
        queue = Queue()
        with self.server.lock:
            if not self.server.available:
                self.reply(1, "")
                return
            self.server.subscribers.add(queue)
            count = len(self.server.subscribers)
            self.server.max_subscribers = max(count, self.server.max_subscribers)
        try:
            while (event := queue.get()) is not None:
                self.reply(0, event)
        finally:
            with self.server.lock:
                self.server.subscribers.remove(queue)


class Desktop:
    def __init__(self, folder):
        self.folder = folder
        self.identity = {}
        self.uid, self.gid = os.getuid(), os.getgid()
        if self.uid == 0:
            desktop = pwd.getpwnam("desktop")
            self.uid, self.gid = desktop.pw_uid, desktop.pw_gid
            self.identity = {"user": self.uid, "group": self.gid, "extra_groups": []}
        folder.chmod(0o755)
        for name in ("runtime", "home", "cache", "config", "state"):
            path = folder / name
            path.mkdir(mode=0o700)
            if os.getuid() == 0:
                os.chown(path, self.uid, self.gid)
        commands = folder / "commands"
        commands.mkdir()
        commands.chmod(0o755)
        for name in ("pactl", "wpctl"):
            (commands / name).symlink_to(APP / "repro/audio-command")
        self.env = {
            "PATH": f"{commands}:/app/bin:/app/repro:/usr/bin",
            "HOME": str(folder / "home"),
            "XDG_RUNTIME_DIR": str(folder / "runtime"),
            "XDG_CONFIG_HOME": str(folder / "config"),
            "XDG_CACHE_HOME": str(folder / "cache"),
            "XDG_STATE_HOME": str(folder / "state"),
            "QT_QPA_PLATFORM": "offscreen",
            "QT_QUICK_BACKEND": "software",
            "FIXTURE_AUDIO_SOCKET": str(folder / "audio"),
            "LC_ALL": "C.UTF-8",
        }
        self.daemon = AudioDaemon(folder / "audio")
        self.thread = Thread(target=self.daemon.serve_forever, daemon=True)
        self.thread.start()
        self.process = None

    def start(self):
        with (self.folder / "shell.log").open("w") as log:
            self.process = subprocess.Popen(
                ["quickshell", "--no-duplicate", "--path", "/app/shell.qml"],
                env=self.env, stdout=log, stderr=subprocess.STDOUT,
                start_new_session=True, **self.identity,
            )

        def ready():
            if self.process.poll() is not None:
                raise RuntimeError("Quickshell exited at startup")
            return self.command("omarchy-shell", "-q", "desktop", "inspect", check=False).returncode == 0

        wait_for(ready, "Quickshell IPC did not start")

    def command(self, *args, check=True):
        result = subprocess.run(args, env=self.env, capture_output=True, text=True,
                                timeout=5, **self.identity)
        if check and result.returncode:
            raise RuntimeError(f"{args[0]} exited {result.returncode}: {result.stderr.strip()}")
        return result

    def configure(self, **machine):
        self.command("omarchy-shell", "-q", "desktop", "configure", json.dumps(machine))

    def inspect(self):
        return json.loads(self.command("omarchy-shell", "-q", "desktop", "inspect").stdout)

    def close(self):
        self.daemon.disconnect()
        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.daemon.shutdown()
        self.daemon.server_close()


@contextmanager
def desktop():
    with TemporaryDirectory(prefix="omarchy-audio-") as directory:
        shell = Desktop(Path(directory))
        try:
            yield shell
        except Exception:
            log = shell.folder / "shell.log"
            if log.exists():
                print(log.read_text()[-4000:], flush=True)
            raise
        finally:
            shell.close()


def analog(name, label, speaker, headphones, line="Line Out"):
    node = {"name": name, "description": label, "audio": {}}
    sink = {
        "name": name,
        "active_port": "analog-output-speaker",
        "ports": [
            {"name": "analog-output-speaker", "type": "Speaker", "description": speaker},
            {"name": "analog-output-headphones", "type": "Headphones", "description": headphones},
            {"name": "analog-output-lineout", "type": "Line", "description": line},
        ],
    }
    return node, sink
