"""Run with dbus-run-session -- python /app/demo.py."""
import subprocess
import sys

from gi.repository import Gio, GLib
from session import NAME, PATHS


def restart():
    with subprocess.Popen([sys.executable, "/app/shell.py"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as bridge:
        print(bridge.stdout.readline().strip(), flush=True)
        bridge.stdin.close()
        bridge.wait(timeout=3)


if __name__ == "__main__":
    service = subprocess.Popen([sys.executable, "/app/session.py"], stdout=subprocess.PIPE)
    try:
        if service.stdout.readline() != b"ready\n":
            raise SystemExit("session did not start")
        conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        conn.call_sync(NAME, PATHS[0], NAME, "Inhibit",
                       GLib.Variant("(ss)", ("Browser", "Video Wake Lock")), None,
                       Gio.DBusCallFlags.NONE, 3000, None)
        print("Playing a video")
        restart()
        print("Theme changed. Same browser, new shell")
        restart()
    finally:
        service.terminate()
        service.wait(timeout=3)
