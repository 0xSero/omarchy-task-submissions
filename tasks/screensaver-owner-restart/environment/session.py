"""Run the session side of Omarchy's ScreenSaver service on a private bus."""
import json
import random

from gi.repository import Gio, GLib
from registry import Registry

NAME = "org.freedesktop.ScreenSaver"
PATHS = ("/org/freedesktop/ScreenSaver", "/ScreenSaver")
MONITOR = "org.omarchy.ScreenSaverInhibit"
OBJECT = "/org/omarchy/ScreenSaverInhibit"
XML = f"""
<node>
  <interface name="{NAME}">
    <method name="Inhibit">
      <arg type="s" direction="in"/><arg type="s" direction="in"/>
      <arg type="u" direction="out"/>
    </method>
    <method name="UnInhibit"><arg type="u" direction="in"/></method>
  </interface>
  <interface name="{MONITOR}">
    <method name="GetInhibitors"><arg type="s" direction="out"/></method>
    <signal name="Changed"><arg type="s"/></signal>
  </interface>
</node>
"""


def serve():
    registry = Registry(random.randint(1, 0x7fffffff))
    bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
    loop = GLib.MainLoop()

    def payload():
        return GLib.Variant("(s)", (json.dumps({"inhibitors": registry.rows()}),))

    def notify(before):
        if before != registry.rows():
            bus.emit_signal(None, OBJECT, MONITOR, "Changed", payload())

    def call(conn, sender, path, interface, method, args, reply):
        if method == "GetInhibitors":
            reply.return_value(payload())
            return
        before = registry.rows()
        if method == "Inhibit":
            try:
                cookie = registry.inhibit(sender, *args.unpack())
            except OverflowError:
                reply.return_dbus_error("org.freedesktop.DBus.Error.LimitsExceeded", "registry full")
                return
            reply.return_value(GLib.Variant("(u)", (cookie,)))
        else:
            registry.release(sender, *args.unpack())
            reply.return_value(None)
        notify(before)

    def changed(conn, sender, path, interface, signal, args):
        before = registry.rows()
        registry.owner_changed(*args.unpack())
        notify(before)

    xml = Gio.DBusNodeInfo.new_for_xml(XML)
    for path in PATHS:
        bus.register_object(path, xml.lookup_interface(NAME), call, None, None)
    bus.register_object(OBJECT, xml.lookup_interface(MONITOR), call, None, None)
    bus.signal_subscribe("org.freedesktop.DBus", "org.freedesktop.DBus", "NameOwnerChanged",
                         "/org/freedesktop/DBus", None, Gio.DBusSignalFlags.NONE, changed)
    result = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                           "RequestName", GLib.Variant("(su)", (NAME, 4)), None,
                           Gio.DBusCallFlags.NONE, 3000, None)
    if result.unpack()[0] != 1:
        raise SystemExit("Name already owned")
    print("ready", flush=True)
    loop.run()


if __name__ == "__main__":
    serve()
