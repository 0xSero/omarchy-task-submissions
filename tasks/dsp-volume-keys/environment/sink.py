"""Omarchy switcher and volume keys both use this resolver."""
import json
import subprocess
import sys


def pactl(*args):
    return subprocess.check_output(["pactl", *args], text=True).strip()


def rows(kind):
    return json.loads(pactl("-f", "json", "list", kind))


def resolve(name=None):
    name = name or pactl("get-default-sink")
    sinks = {s["index"]: s for s in rows("sinks")}
    if name.startswith(("alsa_output.", "bluez_output.")):
        return next(s for s in sinks.values() if s["name"] == name)
    for stream in rows("sink-inputs"):
        if stream["properties"].get("node.name", "").startswith(name):
            return sinks[stream["sink"]]
    raise ValueError("unavailable")


if __name__ == "__main__":
    if len(sys.argv) > 2:
        sys.exit(2)
    print(resolve(*sys.argv[1:])["name"])
