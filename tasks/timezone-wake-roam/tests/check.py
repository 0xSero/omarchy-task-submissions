"""Drive the CLI as separate wake, network and notification processes."""
import os
import random
import select
import signal
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from datetime import datetime
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

CMD = "/app/bin/omarchy-network-suggest-timezone"
A = "12121212-1234-4567-8abc-123456abcdef"
B = "34343434-1234-4567-8abc-123456abcdef"
HOME = "America/New_York"
EAST = "Asia/Kathmandu"
WEST = "America/Vancouver"
ZONES = [HOME, EAST, WEST, "Asia/Tokyo", "Europe/London", "Africa/Abidjan",
         "Pacific/Honolulu", "Pacific/Kiritimati", "Pacific/Chatham", "Etc/GMT+5",
         "Asia/Kolkata", "Australia/Lord_Howe", "America/Toronto", "America/St_Johns"]


def local(zone, epoch):
    return datetime.fromtimestamp(epoch, ZoneInfo(zone)).strftime("%H:%M")


class Wake(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.station = Path(folder.name)
        runtime = self.station / "user runtime"
        runtime.mkdir()
        self.env = dict(os.environ, STATION=folder.name, XDG_RUNTIME_DIR=str(runtime),
                        PATH="/app/bin:/usr/local/bin:/usr/bin:/bin", TZ="Asia/Tokyo")
        self.epoch = 1772953800
        self.put("zones", "\n".join(ZONES))
        self.put("current", HOME)
        self.put("events", "")
        self.connect()

    def put(self, filename, text):
        (self.station / filename).write_text(text + "\n")

    def connect(self, device="wlan0", profile=A, kind="wifi", families="46"):
        self.put("link-" + device, kind + "\n" + profile)
        for family, route in [
            ("4", f"1.1.1.1 via 192.0.2.1 dev {device} src 192.0.2.2 uid 1000\n    cache"),
            ("6", f"2606:4700:4700::1111 dev {device} src 2001:db8::6 metric 600"),
        ]:
            if family in families:
                self.put("route" + family, route)
            else:
                (self.station / ("route" + family)).unlink(missing_ok=True)

    def events(self, kind=None):
        lines = (self.station / "events").read_text().splitlines()
        return [line.split() for line in lines if line and (not kind or line.split()[0] == kind)]

    def invoke(self, *args, guess=EAST):
        p = subprocess.run([CMD, *args], capture_output=True, text=True, timeout=4,
                           env=dict(self.env, GUESS=guess, OMARCHY_EPOCH=str(self.epoch)))
        self.assertEqual(p.returncode, 0, (args, p.stdout, p.stderr))

    def card(self):
        offers = self.events("offer")
        self.assertTrue(offers, self.events())
        self.assertEqual(len(offers[-1]), 7)
        return offers[-1][1:5]

    def click(self, card):
        lookups, posts = self.events("lookup"), self.events("offer")
        self.invoke("switch", *card)
        self.assertEqual(self.events("lookup"), lookups)
        self.assertEqual(self.events("offer"), posts)

    def assert_quiet(self):
        self.assertFalse(self.events("apply"))
        self.assertFalse(self.events("refresh"))

    @contextmanager
    def paused_lookup(self, guess=EAST):
        # Only the mock location service knows about the FIFOs. An arriving
        # request is the barrier. Timeouts are just deadlock bounds.
        gate = Path(tempfile.mkdtemp(dir=self.station))
        ready, proceed = gate / "ready", gate / "continue"
        for path in (ready, proceed):
            os.mkfifo(path)
        reader = os.open(ready, os.O_RDWR | os.O_NONBLOCK)
        writer = os.open(proceed, os.O_RDWR | os.O_NONBLOCK)
        env = dict(self.env, GUESS=guess, GATE=str(gate), OMARCHY_EPOCH=str(self.epoch))
        p = subprocess.Popen([CMD], start_new_session=True, env=env,
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            if not select.select([reader], [], [], 4)[0]:
                self.fail("No location request arrived")
            self.assertEqual(os.read(reader, 64), b"lookup\n")
            yield
            os.write(writer, b"finish\n")
            _, err = p.communicate(timeout=4)
            self.assertEqual(p.returncode, 0, err)
        finally:
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
            p.stderr.close()
            os.close(reader)
            os.close(writer)

    def test_no_location_request_over_uncertain_routes(self):
        for kind, profile in [("tun", A), ("wireguard", A), ("bridge", B),
                              ("wifi", "-" * 36), ("ethernet", A.upper())]:
            self.connect("uplink", profile, kind)
            self.invoke()
        self.connect(families="")
        self.invoke()
        for other in ("tailscale0", "enp2s0"):
            self.connect()
            self.put("link-" + other, "ethernet\n" + A)
            self.put("route6", "2606:4700:4700::1111 dev " + other)
            self.invoke()
        self.put("route6", "2606:4700:4700::1111 nodev wlan0")
        self.invoke()
        self.put("route6", "unreachable 2606:4700:4700::1111 metric 128")
        self.invoke()
        self.connect()
        (self.station / "link-wlan0").unlink()
        self.invoke()
        self.assertEqual(self.events(), [])

    def test_seeded_local_previews_and_single_stack_profiles(self):
        rng = random.Random(22981)
        # Generate in a fixed order. The independent CLI invocations can
        # overlap because each station has its own runtime and event log.
        samples = []
        for i in range(30):
            profile = str(UUID(int=rng.getrandbits(128)))
            family = ["4", "6", "46"][i % 3]
            kind = rng.choice(["wifi", "ethernet"])
            source, target = rng.sample(ZONES, 2)
            epoch = rng.randrange(1735689600, 1830297600)
            samples.append((i, profile, family, kind, source, target, epoch))

        def preview(sample):
            i, profile, family, kind, source, target, epoch = sample
            case = Wake()
            try:
                case.setUp()
                case.connect(f"dev{i}", profile, kind, family)
                case.put("current", source)
                case.epoch = epoch
                case.invoke(guess=target)
                return case.events()
            finally:
                case.doCleanups()

        with ThreadPoolExecutor(max_workers=3) as pool:
            for sample, events in zip(samples, pool.map(preview, samples)):
                i, profile, family, kind, source, target, epoch = sample
                here, there = local(source, epoch), local(target, epoch)
                expected = [["lookup", "0"]]
                if here != there:
                    self.assertEqual(len(events), 2, sample)
                    self.assertEqual(len(events[1]), 7, sample)
                    expected.append(["offer", events[1][1], profile, source, target, here, there])
                self.assertEqual(events, expected, sample)

    def test_invalid_or_same_wall_time(self):
        for value in ("", "America/New", "Mars/Olympus", "Asia/Singapore", "Asia/Tokyo\nEurope/London",
                      "America/Toronto", HOME):
            self.invoke(guess=value)
        self.put("current", "Pacific/Honolulu")
        self.invoke(guess="Pacific/Kiritimati")
        self.assertEqual(self.events("offer"), [])
        self.assert_quiet()

    def test_ordinary_offer_and_single_use_after_success(self):
        self.invoke()
        card = self.card()
        self.assertEqual(card[1:], [A, HOME, EAST])
        self.assertEqual(self.events("offer")[0][-2:], ["03:10", "12:55"])
        self.assert_quiet()
        self.click(card)
        self.assertEqual(self.events()[-2:], [["apply", EAST], ["refresh"]])
        self.put("current", HOME)
        self.click(card)
        self.assertEqual(self.events("apply"), [["apply", EAST]])
        self.assertEqual(self.events("refresh"), [["refresh"]])
        self.invoke()
        self.assertEqual(len(self.events("offer")), 2)

    def test_per_profile_suppression_and_other_card_survives(self):
        self.invoke()
        a = self.card()
        self.invoke()
        self.connect(profile=B)
        self.invoke()
        b = self.card()
        self.invoke()
        self.click(a)
        self.assert_quiet()
        self.click(b)
        self.put("current", HOME)
        self.connect(profile=A)
        self.invoke()
        self.assertEqual(len(self.events("offer")), 2)
        self.click(a)
        self.assertEqual(self.events("apply"), [["apply", EAST]] * 2)

    def test_old_card_cannot_reappear_for_same_pair(self):
        self.invoke()
        old = self.card()
        self.invoke(guess=WEST)
        self.invoke()
        latest = self.card()
        self.assertNotEqual(old[0], latest[0])
        self.click(old)
        self.click([latest[0], A, HOME, WEST])
        self.click([latest[0], B, HOME, EAST])
        self.click([latest[0], A, WEST, EAST])
        self.assert_quiet()
        self.click(latest)
        self.assertEqual(self.events("apply"), [["apply", EAST]])

    def test_same_target_after_a_manual_change_is_a_different_offer(self):
        self.invoke()
        old = self.card()
        self.put("current", WEST)
        self.invoke()
        new = self.card()
        self.assertEqual(new[1:], [A, WEST, EAST])
        self.click(old)
        self.assert_quiet()
        self.click(new)
        self.assertEqual(self.events("apply"), [["apply", EAST]])

    def test_rejected_post_leaves_previous_click_valid(self):
        self.invoke()
        card = self.card()
        (self.station / "fail-offer").touch()
        self.invoke(guess=WEST)
        self.click(card)
        self.assertEqual(self.events("apply"), [["apply", EAST]])
        self.assertEqual(self.events("refresh"), [["refresh"]])

    def test_click_after_roam_manual_change_or_zone_removal(self):
        self.invoke()
        card = self.card()
        self.invoke(guess="Mars/Olympus")
        self.put("route6", "2606:4700:4700::1111 dev tailscale0")
        self.click(card)
        self.connect(profile=B)
        self.click(card)
        self.connect()
        self.put("current", WEST)
        self.click(card)
        self.put("current", HOME)
        self.put("zones", HOME)
        self.click(card)
        self.assert_quiet()
        # All those skips leave the original card available for an explicit retry.
        self.put("zones", "\n".join(ZONES))
        self.click(card)
        self.assertEqual(self.events("apply"), [["apply", EAST]])
        self.assertEqual(self.events("refresh"), [["refresh"]])

    def test_new_login_forgets_both_the_card_and_suppression(self):
        self.invoke()
        old = self.card()
        runtime = self.station / "next login"
        runtime.mkdir()
        self.env["XDG_RUNTIME_DIR"] = str(runtime)
        self.click(old)
        self.assert_quiet()
        self.invoke()
        self.assertEqual(len(self.events("offer")), 2)
        self.assertEqual(self.card()[1:], old[1:])
        self.assertNotEqual(self.card()[0], old[0])

    def test_dst_can_make_times_equal_before_a_click(self):
        self.put("current", "Europe/London")
        self.epoch = 1782864000  # July
        self.invoke(guess="Africa/Abidjan")
        card = self.card()
        self.epoch = 1796083200  # December
        self.invoke(guess="Africa/Abidjan")
        self.click(card)
        self.assert_quiet()
        # Neither the equal-time lookup nor the skipped click consumes it.
        self.epoch = 1814400000  # the following July
        self.assertEqual(len(self.events("offer")), 1)
        self.click(card)
        self.assertEqual(self.events("apply"), [["apply", "Africa/Abidjan"]])
        self.assertEqual(self.events("refresh"), [["refresh"]])

    def test_rejected_offer_and_failed_apply_are_retryable(self):
        self.invoke()
        first = self.card()
        (self.station / "fail-offer").touch()
        self.invoke(guess=WEST)
        (self.station / "fail-offer").unlink()
        self.invoke()
        self.assertEqual(self.card(), first)
        self.assertEqual(self.events("rejected"), [["rejected"]])
        self.invoke(guess=WEST)
        next_card = self.card()
        self.assertEqual(next_card[1:], [A, HOME, WEST])
        (self.station / "fail-apply").touch()
        self.click(next_card)
        self.assertFalse(self.events("refresh"))
        (self.station / "fail-apply").unlink()
        self.click(next_card)
        self.assertEqual(self.events("apply"), [["apply", WEST]] * 2)
        self.assertEqual(self.events("refresh"), [["refresh"]])

    def test_revalidate_after_location_reply(self):
        with self.paused_lookup():
            self.connect(profile=B)
        with self.paused_lookup():
            self.put("current", WEST)
        with self.paused_lookup():
            self.put("route4", "1.1.1.1 dev wg0")
        self.assertEqual(self.events(), [["lookup", "0"]] * 3)

    def test_reversed_completion_order_and_newer_lookup_failure(self):
        with self.paused_lookup():
            self.invoke(guess=WEST)
            self.assertEqual(self.card()[1:], [A, HOME, WEST])
        with self.paused_lookup("Asia/Tokyo"):
            self.invoke(guess="")
        self.assertEqual([event[4] for event in self.events("offer")], [WEST])
        self.assertEqual(len(self.events("lookup")), 4)
        # Superseding a pending lookup must not revoke a posted offer.
        self.click(self.card())
        self.assertEqual(self.events("apply"), [["apply", WEST]])
        self.assertEqual(self.events("refresh"), [["refresh"]])

    def test_first_of_three_returns_while_two_newer_lookups_are_pending(self):
        # Start A, B, C. Complete A, C, B. A has already lost the right
        # to post even though no other result has arrived yet.
        with ExitStack() as newer:
            with self.paused_lookup():
                newer.enter_context(self.paused_lookup("Asia/Tokyo"))
                newer.enter_context(self.paused_lookup(WEST))
            self.assertEqual(self.events(), [["lookup", "0"]] * 3)
        self.assertEqual([event[2:5] for event in self.events("offer")], [[A, HOME, WEST]])
        self.assert_quiet()

    def test_pending_check_does_not_block_click(self):
        self.invoke()
        card = self.card()
        with self.paused_lookup(WEST):
            self.click(card)
        self.assertEqual(self.events("apply"), [["apply", EAST]])
        self.assertEqual(len(self.events("offer")), 1)

    def test_independent_profiles_do_not_cancel_each_other(self):
        with self.paused_lookup():
            self.connect(profile=B)
            self.invoke(guess=WEST)
            self.connect(profile=A)
        self.assertEqual([event[2:5] for event in self.events("offer")],
                         [[B, HOME, WEST], [A, HOME, EAST]])
        self.assert_quiet()


if __name__ == "__main__":
    unittest.main()
