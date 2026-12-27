"""Judge observable behavior with real files and synthetic keyboard services."""

import itertools
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, "/app")
from seat import Seat
from bridge import on_session, picker, save


# Fixed catalog expectations, independent of the submitter's implementation.
LATIN = ("pt", "us", "us:dvorak", "rs:latin", "de:neo")
OTHER = ("ru", "us:rus", "rs:latinunicode", "jp")
OLD = "# prior preference\nXKBLAYOUT=us,ru,pt\nXKBVARIANT=,,\nXKBDEFAULT=ru\n"


def image(tokens, default=None):
    parts = [token.split(":") for token in tokens]
    text = "XKBLAYOUT=" + ",".join(p[0] for p in parts) + "\n"
    text += "XKBVARIANT=" + ",".join(p[-1] if len(p) == 2 else "" for p in parts) + "\n"
    if default:
        text += "XKBDEFAULT=" + default + "\n"
    return text


def positions(host):
    return {device["name"]: device["active_layout_index"] for device in host.devices()}


def snapshot(host):
    return host.read(), host.live(), host.group(), host.devices()


def make_host(folder, text=OLD, reject=None, group="us"):
    path = Path(folder, "keyboard-layouts")
    if text is None:
        path.unlink(missing_ok=True)
    else:
        path.write_text(text)
    initial = 2 if text else 0
    devices = [
        dict(name="Built in", active_layout_index=initial),
        dict(name="USB-A", active_layout_index=0),
        dict(name="virtual", active_layout_index=None),
        dict(name="tablet", layout="hu,gr", variant=",", active_layout_index=1, private=True),
    ]
    return Seat(folder, devices, group, reject)


class Keyboard(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = temp.name

    def check_positions(self, host, target):
        self.assertEqual(positions(host), {"Built in": target, "USB-A": target,
                                          "virtual": None, "tablet": 1})

    def test_remove_then_promote_portuguese(self):
        host = make_host(self.home)
        save(host, ["ru", "pt"])
        self.assertEqual(host.live(), ("pt,ru", ""))
        self.assertEqual(host.group(), "pt")
        self.assertEqual(picker(host), ["ru", "pt"])
        self.check_positions(host, 1)
        # The map stays identical. Both physical devices retain index 1.
        save(host, ["pt", "ru"])
        self.assertEqual(host.read(), "XKBLAYOUT=pt,ru\nXKBVARIANT=,\n")
        self.check_positions(host, 0)

    def test_cycle_properties(self):
        checked = 0
        for size in (1, 2, 3):
            for picks in itertools.permutations(LATIN + OTHER, size):
                with self.subTest(picks=picks):
                    host = make_host(self.home)
                    requested = list(picks)
                    save(host, requested)
                    self.assertEqual(requested, list(picks))
                    cycle = list(picks)
                    if not set(LATIN).intersection(picks):
                        cycle.append("us")
                    first = next(t for t in cycle if t in LATIN)
                    # Derive physical order from successor relations.
                    following = dict(zip(cycle, cycle[1:] + cycle[:1]))
                    physical = [first]
                    while len(physical) != len(cycle):
                        physical.append(following[physical[-1]])
                    wanted = image(physical, None if first == picks[0] else picks[0])
                    self.assertEqual(host.read(), wanted)
                    self.assertEqual(host.group(), first)
                    self.check_positions(host, physical.index(picks[0]))
                    self.assertFalse(any(e[0] == "switch" and e[1] in ("virtual", "tablet")
                                         for e in host.events))
                    # Reload from disk in a fresh desktop to catch process-only fixes.
                    fresh = make_host(self.home, host.read(), group=first)
                    self.assertEqual(picker(fresh), cycle)
                    self.assertEqual(fresh.events, [])
                    on_session(fresh, "login")
                    if first != picks[0]:
                        self.check_positions(fresh, physical.index(picks[0]))
                    checked += 1
        self.assertEqual(checked, 585)

    def test_login_matches_full_map_and_survives_manual_switch(self):
        physical = ["us:dvorak", "pt", "us:rus"]
        host = make_host(self.home, image(physical, "us:rus"), group=physical[0])
        # One device uses the same base names with a different variant.
        host = Seat(self.home, [
            dict(name="desk deck", layout="us,pt,us", variant="dvorak,,rus",
                 active_layout_index=0, private=True),
            dict(name="other map", layout="us,pt,us", variant="dvorak,,chr",
                 active_layout_index=1, private=True),
            *host.devices()[:3]
        ], host.group())
        self.assertEqual(picker(host), ["us:rus", "us:dvorak", "pt"])
        on_session(host, "login")
        self.assertCountEqual(host.events, [("switch", "USB-A", 2),
                                            ("switch", "desk deck", 2)])
        host.switch("USB-A", 1)
        host.events.clear()
        manual = snapshot(host)
        on_session(host, "reload")
        self.assertEqual(picker(host), ["us:rus", "us:dvorak", "pt"])
        self.assertEqual(snapshot(host), manual)
        self.assertEqual(host.events, [])
        on_session(host, "login")
        on_session(host, "login")
        self.assertEqual(host.events, [("switch", "USB-A", 2)])

    def test_variant_padding(self):
        host = make_host(self.home, image(["de:neo", "ru", "pt"], "ru"), group="de:neo")
        host = Seat(self.home, [
            dict(name="deck", layout="de,ru,pt", variant="neo,,",
                 active_layout_index=0, private=True),
            dict(name="built in", active_layout_index=1),
        ], host.group())
        on_session(host, "login")
        self.assertEqual(host.events, [("switch", "deck", 1)])

    def test_stale_file_does_not_drive_live_session(self):
        active = ["us:dvorak", "pt", "ru"]
        for text in [None, image(active), image(active, "us"), image(active, "jp"),
                     image(["us:dvorak", "ru", "pt"], "ru"),
                     image(["us", "pt", "ru"], "ru")]:
            with self.subTest(text=text):
                host = make_host(self.home, image(active, "ru"), group=active[0])
                host.write(text)  # changed on disk, compositor still on the old map
                host.events.clear()
                before = snapshot(host)
                self.assertEqual(picker(host), active)
                on_session(host, "login")
                self.assertEqual(host.events, [])
                self.assertEqual(snapshot(host), before)

    def test_refused_variant_only_change(self):
        # Matching layout names do not imply that the new variant loaded.
        previous = image(["us:dvorak", "ru"], "ru")
        host = make_host(self.home, previous, "map", group="us:dvorak")
        before = snapshot(host)
        with self.assertRaises(RuntimeError):
            save(host, ["ru", "us:colemak"])
        self.assertEqual(snapshot(host), before)
        self.assertNotIn(("group", "us:colemak"), host.events)

    def test_rejection_undoes_map_shrink_and_retries(self):
        for original in (OLD, None):
            for failure in ("map", "group"):
                with self.subTest(original=original, failure=failure):
                    host = make_host(self.home, original, failure)
                    before = snapshot(host)
                    with self.assertRaises(RuntimeError):
                        save(host, ["de:neo"])
                    self.assertEqual(snapshot(host), before)
                    self.assertFalse(any(e[0] == "switch" and e[1] in ("tablet", "virtual")
                                         for e in host.events))
                    save(host, ["de:neo"])
                    self.assertEqual(host.group(), "de:neo")
                    self.assertEqual(host.read(), image(["de:neo"]))
                    self.check_positions(host, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2, failfast=True)
