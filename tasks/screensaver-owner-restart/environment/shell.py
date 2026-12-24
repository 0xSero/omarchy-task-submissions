"""Pipe a sequence of JSON snapshots to one Omarchy shell."""
import json
import os
import sys

from gi.repository import Gio, GLib
from bridge import Bridge
from session import MONITOR, NAME, OBJECT


def rows(params):
    return json.loads(params.unpack()[0])["inhibitors"]


class Bus:
    def __init__(self, connection):
        self.conn = connection

    def listen(self, owner, callback):
        def changed(conn, sender, path, interface, signal, params):
            callback(rows(params))

        tag = self.conn.signal_subscribe(owner, MONITOR, "Changed", OBJECT, None,
                                         Gio.DBusSignalFlags.NONE, changed)
        return lambda: self.conn.signal_unsubscribe(tag)

    def snapshot(self, owner, callback):
        def finished(conn, result):
            try:
                reply = conn.call_finish(result)
            except GLib.Error:  # disconnection triggers the name watcher
                return
            callback(rows(reply))

        self.conn.call(owner, OBJECT, MONITOR, "GetInhibitors", None, None,
                       Gio.DBusCallFlags.NONE, -1, None, finished)


def main():
    loop = GLib.MainLoop()
    conn = Gio.bus_get_sync(Gio.BusType.SESSION, None)

    def publish(items):
        try:
            print(json.dumps({"inhibitors": items}), flush=True)
        except BrokenPipeError:
            os._exit(0)

    def stdin_event(fd, condition):
        if not os.read(fd, 4096):
            loop.quit()
            return False
        return True

    bridge = Bridge(Bus(conn), publish)
    Gio.bus_watch_name_on_connection(
        conn, NAME, Gio.BusNameWatcherFlags.NONE,
        lambda conn, name, owner: bridge.owner_changed(owner),
        lambda conn, name: bridge.owner_changed(None),
    )
    GLib.io_add_watch(sys.stdin.fileno(), GLib.PRIORITY_DEFAULT,
                      GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, stdin_event)
    loop.run()


if __name__ == "__main__":
    main()
