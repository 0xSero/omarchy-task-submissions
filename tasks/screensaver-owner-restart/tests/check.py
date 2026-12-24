"""Drive the real private bus first, then deliberately permute callback delivery."""
import json
import os
import select
import subprocess
import sys
import unittest
from copy import deepcopy
from itertools import permutations

from gi.repository import Gio, GLib

sys.path.insert(0, "/app")
from bridge import Bridge
from registry import Registry
from session import MONITOR, NAME, OBJECT, PATHS

DBUS = "org.freedesktop.DBus"
DBPATH = "/org/freedesktop/DBus"


def row(app, reason="Video"):
    return {"app": app, "reason": reason}


def call(peer, dest, path, interface, method, signature=None, *args):
    params = GLib.Variant(signature, args) if signature else None
    result = peer.call_sync(dest, path, interface, method, params, None,
                            Gio.DBusCallFlags.NONE, 3000, None)
    return result.unpack()


def acquire(peer, app, path=0):
    return call(peer, NAME, PATHS[path], NAME, "Inhibit", "(ss)", app, "Video")[0]


def release(peer, token, path=0):
    call(peer, NAME, PATHS[path], NAME, "UnInhibit", "(u)", token)


def read_line(process):
    if not select.select([process.stdout], [], [], 4)[0]:
        raise AssertionError("No response from " + str(process.args))
    line = process.stdout.readline()
    if not line:
        raise AssertionError("Process exited early " + str(process.args))
    return line


class Desktop(unittest.TestCase):
    """Each peer has a separate connection, even for two instances of one app."""

    def peer(self):
        flags = Gio.DBusConnectionFlags
        peer = Gio.DBusConnection.new_for_address_sync(
            os.environ["DBUS_SESSION_BUS_ADDRESS"],
            flags.AUTHENTICATION_CLIENT | flags.MESSAGE_BUS_CONNECTION, None, None,
        )
        self.addCleanup(lambda: None if peer.is_closed() else peer.close_sync(None))
        return peer

    def launch(self, script):
        p = subprocess.Popen([sys.executable, "/app/" + script], bufsize=0,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.stdin.close)
        self.addCleanup(p.wait, 3)
        self.addCleanup(p.kill)
        return p

    def service(self):
        p = self.launch("session.py")
        self.assertEqual(read_line(p), b"ready\n")
        return p

    def view(self, shell, *rows):
        self.assertEqual(json.loads(read_line(shell)), {"inhibitors": list(rows)})

    def snapshot(self, client):
        data, = call(client, NAME, OBJECT, MONITOR, "GetInhibitors")
        return json.loads(data)["inhibitors"]

    def test_shell_starts_before_the_session_service(self):
        shell = self.launch("shell.py")
        self.view(shell)
        self.service()
        player = self.peer()
        acquire(player, "First")
        self.view(shell, row("First"))

    def test_player_without_a_restart(self):
        self.service()
        player = self.peer()
        shell = self.launch("shell.py")
        self.view(shell)
        token = acquire(player, "Player")
        self.view(shell, row("Player"))
        release(player, token)
        self.view(shell)
        self.assertEqual(self.snapshot(player), [])

    def test_shell_restart_and_release_of_pre_restart_cookie(self):
        self.service()
        player = self.peer()
        token = acquire(player, "VLC", 1)
        first = self.launch("shell.py")
        self.view(first, row("VLC"))
        first.stdin.close()
        self.assertEqual(first.wait(timeout=3), 0)
        browser = self.peer()
        later = acquire(browser, "Browser")
        second = self.launch("shell.py")
        self.view(second, row("VLC"), row("Browser"))
        release(player, token)
        self.view(second, row("Browser"))
        release(browser, later, 1)
        self.view(second)

    def test_exit_one_player_with_alias_and_two_cookies(self):
        self.service()
        a, b = self.peer(), self.peer()
        alias = "org.mpris.MediaPlayer2.video"
        call(a, DBUS, DBPATH, DBUS, "RequestName", "(su)", alias, 4)
        first = acquire(a, "Player")
        second = acquire(b, "Player", 1)
        third = acquire(a, "Other", 1)
        self.assertEqual(len({first, second, third}), 3)
        self.assertNotIn(0, (first, second, third))
        call(a, DBUS, DBPATH, DBUS, "ReleaseName", "(s)", alias)
        self.assertEqual(self.snapshot(b), [row("Player"), row("Player"), row("Other")])
        shell = self.launch("shell.py")
        self.view(shell, row("Player"), row("Player"), row("Other"))
        a.close_sync(None)
        self.view(shell, row("Player"))
        release(b, second)
        self.view(shell)

    def test_foreign_release_and_background_audio(self):
        self.service()
        a, b = self.peer(), self.peer()
        token = acquire(a, "Browser")
        release(b, token)
        self.assertEqual(self.snapshot(a), [row("Browser")])
        self.assertEqual(call(b, DBUS, DBPATH, DBUS, "NameHasOwner", "(s)",
                              "org.freedesktop.PowerManagement"), (False,))

    def test_lost_service_clears_shell_and_replacement_recovers(self):
        old = self.service()
        player = self.peer()
        acquire(player, "Before")
        shell = self.launch("shell.py")
        self.view(shell, row("Before"))
        old.terminate()
        old.wait(timeout=3)
        self.view(shell)
        self.service()
        acquire(player, "After", 1)
        self.view(shell, row("After"))

    def test_closed_pipe_does_not_cancel_playback_in_other_shell(self):
        self.service()
        player = self.peer()
        acquire(player, "Browser")
        old, current = self.launch("shell.py"), self.launch("shell.py")
        self.view(old, row("Browser"))
        self.view(current, row("Browser"))
        old.stdout.close()
        second = acquire(player, "Screencast")
        self.view(current, row("Browser"), row("Screencast"))
        self.assertEqual(old.wait(timeout=3), 0)
        release(player, second)
        self.view(current, row("Browser"))
        self.assertEqual(self.snapshot(player), [row("Browser")])


class Cookies(unittest.TestCase):
    def test_wrap_and_release_order(self):
        r = Registry(0xffffffff)
        a = r.inhibit(":1.1", "Player", "Video")
        b = r.inhibit(":1.2", "Browser", "Video")
        self.assertEqual((a, b), (0xffffffff, 1))
        self.assertEqual(r.rows(), [row("Player"), row("Browser")])
        r.release(":1.1", b)
        r.release(":1.2", 99)
        r.release(":1.1", a)
        self.assertEqual(r.rows(), [row("Browser")])

    def test_full_registry_frees_one_slot_without_losing_order(self):
        r = Registry(0, limit=2)
        self.assertEqual(r.inhibit(":1.2", "動画", "a\nb"), 1)
        self.assertEqual(r.inhibit(":1.2", "動画", "a\nb"), 2)
        with self.assertRaises(OverflowError):
            r.inhibit(":1.3", "third", "Video")
        self.assertEqual(r.rows(), [row("動画", "a\nb")] * 2)
        r.release(":1.2", 1)
        self.assertEqual(r.inhibit(":1.3", "third", "Video"), 3)
        self.assertEqual(r.rows(), [row("動画", "a\nb"), row("third")])

    def test_draining_the_last_hold_does_not_restart_the_counter(self):
        r = Registry(40)
        old = r.inhibit(":1.3", "Browser", "Video")
        r.release(":1.3", old)
        current = r.inhibit(":1.3", "Browser", "Video")
        r.release(":1.3", old)  # a delayed duplicate must not end the new hold
        self.assertEqual(r.rows(), [row("Browser")])
        self.assertEqual((old, current), (40, 41))
        r.owner_changed(":1.3", ":1.3", "")
        self.assertEqual(r.rows(), [])
        self.assertEqual(r.inhibit(":1.4", "Next", "Video"), 42)

    def test_identical_holds_released_out_of_order(self):
        r = Registry(20)
        app, reason = " Player ", " Video\n"
        first = r.inhibit(":1.5", app, reason)
        r.inhibit(":1.6", "Browser", "Audio")
        last = r.inhibit(":1.5", app, reason)
        self.assertNotEqual(first, last)
        r.release(":1.5", last)
        r.release(":1.5", last)
        self.assertEqual(r.rows(), [row(app, reason), row("Browser", "Audio")])
        r.release(":1.5", first)
        self.assertEqual(r.rows(), [row("Browser", "Audio")])

    def test_only_unique_name_vanishing_reaps_a_client(self):
        r = Registry(8)
        for owner, app in [(":1.4", "A"), (":1.40", "B"), (":1.4", "C")]:
            r.inhibit(owner, app, "Video")
        r.owner_changed("org.mpris.MediaPlayer2.X", ":1.4", ":1.40")
        r.owner_changed("org.mpris.MediaPlayer2.X", ":1.40", "")
        r.owner_changed(":1.42", "", ":1.42")
        r.owner_changed(":1.99", ":1.99", "")
        self.assertEqual(r.rows(), [row("A"), row("B"), row("C")])
        r.owner_changed(":1.4", ":1.4", "")
        self.assertEqual(r.rows(), [row("B")])


class PendingBus:
    """Separate arrival of a call, the service's next change and the old reply."""
    def __init__(self):
        self.pending = []
        self.active = []
        self.during_call = None

    def listen(self, owner, callback):
        entry = (owner, callback)
        self.active.append(entry)
        return lambda: self.active.remove(entry)

    def snapshot(self, owner, callback):
        self.pending.append((owner, callback))
        if self.during_call is not None:
            self.change(owner, self.during_call)

    def change(self, owner, rows):
        for source, callback in list(self.active):
            if owner == source:
                callback(deepcopy(rows))


class Handoff(unittest.TestCase):
    def setUp(self):
        self.bus = PendingBus()
        self.out = []
        self.bridge = Bridge(self.bus, lambda rows: self.out.append(deepcopy(rows)))

    def test_play_starts_during_snapshot(self):
        playing = [row("Firefox")]
        self.bus.during_call = playing
        self.bridge.owner_changed(":1.3")
        self.assertEqual(self.out, [playing])
        self.bus.pending.pop()[1]([])
        self.assertEqual(self.out, [playing])

    def test_duplicate_empty_signal_can_invalidate_nonempty_snapshot(self):
        self.bridge.owner_changed(None)
        self.assertEqual(self.out, [[]])
        self.assertEqual(self.bus.pending, [])
        self.assertEqual(self.bus.active, [])
        self.bridge.owner_changed(":1.6")
        self.bus.change(":1.6", [])
        self.bus.pending.pop()[1]([row("Stopped")])
        self.assertEqual(self.out, [[]])

    def test_service_lost_before_initial_reply(self):
        self.bridge.owner_changed(":1.3")
        self.assertEqual(len(self.bus.active), 1, "listen while the read is pending")
        self.assertEqual(len(self.bus.pending), 1)
        late_change = self.bus.active[0][1]
        self.bridge.owner_changed(None)
        self.assertEqual(self.out, [[]])
        self.assertFalse(self.bus.active)
        self.bus.pending[0][1]([row("Closed")])
        late_change([row("Queued")])
        self.assertEqual(self.out, [[]])

    def test_name_reacquired_before_queued_callbacks_return(self):
        self.bridge.owner_changed(":1.7")
        self.bus.change(":1.7", [row("Old")])
        self.assertEqual(len(self.bus.active), 1)
        cancelled = self.bus.active[0][1]
        self.bridge.owner_changed(None)
        self.assertFalse(self.bus.active)
        self.bridge.owner_changed(":1.7")
        self.assertEqual(len(self.bus.pending), 2)
        self.bus.pending[1][1]([row("New")])
        cancelled([])
        self.bus.pending[0][1]([row("Ghost")])
        self.assertEqual(self.out, [[row("Old")], [], [row("New")]])

    def test_all_orders_for_two_replies_and_two_signals(self):
        # Two service incarnations. Each read captured state just before
        # playback started. Delivery can cross the ownership boundary.
        for order in permutations(("old read", "old change", "new read", "new change")):
            with self.subTest(order=order):
                bus, log = PendingBus(), []
                bridge = Bridge(bus, log.append)
                bridge.owner_changed(":1.3")
                self.assertEqual(len(bus.active), 1)
                late = bus.active[0][1]
                bridge.owner_changed(":1.4")
                self.assertEqual([name for name, _ in bus.pending], [":1.3", ":1.4"])
                self.assertEqual([name for name, _ in bus.active], [":1.4"])
                events = {
                    "old read": lambda: bus.pending[0][1]([row("Old")]),
                    "old change": lambda: late([row("Retired")]),
                    "new read": lambda: bus.pending[1][1]([]),
                    "new change": lambda: bus.change(":1.4", [row("Playing")]),
                }
                expected = []
                for event in order:
                    events[event]()
                    if event == "new change":
                        expected.append([row("Playing")])
                    if event == "new read" and not expected:
                        expected.append([])
                    self.assertEqual(log, expected)

    def test_reason_changes_during_replacement_snapshot(self):
        before, after = [row("Browser")], [row("Browser", "Screen share")]
        self.bridge.owner_changed(":1.10")
        self.bus.pending.pop()[1](before)
        self.bridge.owner_changed(":1.11")
        self.bus.change(":1.11", after)
        self.assertEqual(self.out, [before, after])
        self.bus.pending.pop()[1](before)
        self.bus.change(":1.11", after)
        self.assertEqual(self.out, [before, after])

    def test_handover_without_gap_and_duplicate_reports(self):
        self.bridge.owner_changed(":1.10")
        self.bridge.owner_changed(":1.10")
        self.assertEqual([owner for owner, _ in self.bus.pending], [":1.10"])
        self.bus.pending.pop()[1]([row("Player")])
        self.bus.change(":1.10", [row("Player")])
        self.bridge.owner_changed(":1.11")
        self.bus.pending.pop()[1]([row("Player")])
        self.assertEqual([owner for owner, _ in self.bus.active], [":1.11"])
        self.bus.change(":1.11", [row("Player")] * 2)
        self.bus.change(":1.11", [])
        self.bridge.owner_changed(None)
        self.assertEqual(self.out, [[row("Player")], [row("Player")] * 2, []])
        self.assertFalse(self.bus.active)

    def test_replacement_preserves_order_and_invalidates_a_stale_read(self):
        before = [row("Player"), row("Browser")]
        after = list(reversed(before))
        self.bridge.owner_changed(":1.5")
        self.bus.pending.pop()[1](before)
        self.bridge.owner_changed(":1.6")
        self.bus.change(":1.6", before)
        self.bus.pending.pop()[1]([])
        self.assertEqual(self.out, [before])
        self.bridge.owner_changed(":1.7")
        self.bus.pending.pop()[1](after)
        self.assertEqual(self.out, [before, after])


if __name__ == "__main__":
    unittest.main()
