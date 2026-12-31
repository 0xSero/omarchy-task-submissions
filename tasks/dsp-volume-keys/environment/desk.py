"""Private PipeWire fixture. All outputs are null sinks. No device access."""
import json
import os
from contextlib import contextmanager
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory, TemporaryFile
from time import monotonic, sleep


def read(*cmd):
    return sp.check_output(cmd, stderr=sp.DEVNULL, text=True, timeout=3).strip()


def pa(*args):
    return read("pactl", *map(str, args))


def sinks():
    return {s["name"]: s for s in json.loads(pa("-f", "json", "list", "sinks"))}


def inputs():
    return {r["properties"]["node.name"]: r
            for r in json.loads(pa("-f", "json", "list", "sink-inputs"))}


def wait(probe, description):
    until = monotonic() + 5
    while monotonic() < until:
        try:
            if probe():
                return
        except (sp.CalledProcessError, KeyError):
            pass
        sleep(.02)
    raise RuntimeError(f"Desk did not settle: {description}")


def select(name):
    pa("set-default-sink", name)
    wait(lambda: pa("get-default-sink") == name, name)


def linked(stream, target):
    return inputs()[stream]["sink"] == sinks()[target]["index"]


def move(stream, target):
    # Set the session manager's live target. Its metadata is separate from
    # the original per-stream properties exposed by the Pulse bridge.
    source = inputs()[stream]["properties"]["object.id"]
    serial = sinks()[target]["properties"]["object.serial"]
    read("pw-metadata", "-n", "default", source, "target.object", serial, "Spa:Id")
    wait(lambda: linked(stream, target), f"move {stream} to {target}")


@contextmanager
def desk():
    """Use inside dbus-run-session. Make readiness observable instead of guessing delays."""
    with TemporaryDirectory() as runtime, TemporaryFile() as log:
        previous = os.environ.copy()
        children = []
        os.environ.update(HOME=runtime, XDG_RUNTIME_DIR=runtime,
                          XDG_CONFIG_HOME=runtime, XDG_STATE_HOME=runtime)

        def launch(*args):
            children.append(sp.Popen(args, stdout=log, stderr=log, stdin=sp.DEVNULL))

        def add(name, stream, target, group=None, peer=None, clock=None):
            capture = f"media.class=Audio/Sink node.name={name}"
            playback = f"node.name={stream}"
            if group:
                capture += f" node.link-group={group}"
                playback += f" node.link-group={peer or group}"
            args = ["-g", clock] if clock else []
            launch("pw-loopback", "-n", name, *args, "-P", target,
                   "--capture-props", capture, "--playback-props", playback)
            wait(lambda: name in sinks() and linked(stream, target), f"{stream} to {target}")

        try:
            launch("pipewire")
            wait(lambda: Path(runtime, "pipewire-0").is_socket(), "PipeWire")
            launch("wireplumber")
            launch("pipewire-pulse")
            wait(lambda: any(obj.get("props", {}).get("metadata.name") == "default"
                             for obj in json.loads(read("pw-dump"))) and pa("info"),
                 "session manager and Pulse server")
            for name in ("alsa_output.headphones", "alsa_output.speakers", "bluez_output.dock"):
                pa("load-module", "module-null-sink", "sink_name=" + name)
                wait(lambda: name in sinks(), name)
            yield add
        except RuntimeError:
            log.seek(0)
            print(log.read()[-1400:].decode(errors="replace"))
            raise
        finally:
            for proc in reversed(children):
                proc.terminate()
            for proc in children:
                try:
                    proc.wait(1)
                except sp.TimeoutExpired:
                    proc.kill()
                    proc.wait()
            os.environ.clear()
            os.environ.update(previous)
