"""Exercise the public shell contract across actual Linux directory changes."""

import random
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, "/app")
from desktop import Desktop

BASE = "menu root\naudio raise\n"
KEYS = {"menu.root", "audio.raise"}
NEW = BASE + "ipc media.next\n"
NEXT = KEYS | {"ipc.media.next"}


class Session(unittest.TestCase):
    def setUp(self):
        self.new_session()

    def new_session(self):
        root = tempfile.TemporaryDirectory(prefix="Channel swap ")
        self.addCleanup(root.cleanup)
        self.file = Path(root.name) / "default" / "omarchy" / "shortcuts"
        self.d = Desktop(self.file)
        self.addCleanup(self.d.close)
        self.expected = []

    def write(self, text, *, atomic=False):
        self.file.parent.mkdir(parents=True, exist_ok=True)
        target = self.file.with_suffix(".new") if atomic else self.file
        target.write_bytes(text.encode() if isinstance(text, str) else text)
        if atomic:
            target.replace(self.file)

    def start(self, text=BASE):
        if text is not None:
            self.write(text)
        self.d.service.update("start")
        self.d.advance()

    def expect(self, active, *, publish=False, wait=None):
        if publish:
            self.expected.append((self.d.now, frozenset(active)))
        self.assertEqual(self.d.history, self.expected, "registration churn or missed change")
        self.assertEqual(self.d.active, active)
        self.assertEqual(self.d.due, None if wait is None else self.d.now + wait,
                         "unexpected wake-up deadline")

    def test_live_edits_are_event_driven(self):
        self.start()
        self.expect(KEYS, publish=True)
        self.file.with_name("notes").write_text(NEW)
        self.write("audio raise\nmenu root\nmenu root\nalien entry\n# notes\n", atomic=True)
        self.d.advance(4000)
        self.expect(KEYS)
        self.write(NEW + "panelAt  omarchy.clock\nbrightness\tlower\n", atomic=True)
        self.d.advance()
        self.expect(NEXT | {"panelAt.omarchy.clock", "brightness.lower"}, publish=True)

    def test_removed_parent_reinstalled_and_edited_again(self):
        self.start()
        self.expect(KEYS, publish=True)
        shutil.rmtree(self.file.parent)
        self.d.advance()
        self.expect(KEYS, wait=250)
        self.write(NEW)
        self.d.advance(250)
        self.expect(NEXT, publish=True)
        self.write(NEW + "panel omarchy.network\n")
        self.d.advance()
        self.expect(NEXT | {"panel.omarchy.network"}, publish=True)

    def test_cold_start_and_second_outage(self):
        self.start(None)
        for _ in range(20):
            self.expect(set(), wait=250)
            self.d.advance(250)
        for _ in range(3):
            self.expect(set(), wait=2000)
            self.d.advance(2000)
        self.write(BASE)
        self.d.advance(2000)
        self.expect(KEYS, publish=True)
        self.file.unlink()
        self.d.advance()
        self.expect(KEYS, wait=250)

    def test_old_inode_and_write_at_subscription_boundary(self):
        self.start()
        self.expect(KEYS, publish=True)
        old = self.file.parent.with_name("previous")
        self.file.parent.rename(old)
        self.d.advance()
        self.expect(KEYS, wait=250)
        self.write(BASE)
        watch = self.d.watch

        def install_during_rebind():
            # Emulate a writer in the blind interval before the kernel attaches.
            self.d.watch = watch
            self.write(NEW, atomic=True)
            watch()

        self.d.watch = install_during_rebind
        self.d.advance(250)
        self.expect(NEXT, publish=True)
        (old / "shortcuts").write_text("")
        self.d.advance(1000)
        self.expect(NEXT)
        self.write(NEW + "menu share\n", atomic=True)
        self.d.advance()
        self.expect(NEXT | {"menu.share"}, publish=True)

    def test_reinstalling_the_same_keys_resets_retries(self):
        self.d.fast_count = 1
        self.start()
        self.expect(KEYS, publish=True)
        shutil.rmtree(self.file.parent)
        self.d.advance(250)
        self.expect(KEYS, wait=2000)
        self.write(BASE, atomic=True)
        self.d.advance(2000)
        self.expect(KEYS)
        self.file.unlink()
        self.d.advance()
        self.expect(KEYS, wait=250)

    def test_burst_does_not_spend_or_starve_retries(self):
        self.d.fast_ms, self.d.fast_count, self.d.slow_ms = 31, 2, 79
        self.start()
        self.expect(KEYS, publish=True)
        self.write(b"\xff")
        self.d.advance()
        for _ in range(2):
            for elapsed in range(1, 31):
                self.d.advance(1)
                self.write(b"menu root\n\xc3")
                self.d.advance()
                self.expect(KEYS, wait=31 - elapsed)
            self.d.advance(1)
        self.expect(KEYS, wait=79)
        self.write(NEW)
        self.d.advance()
        self.expect(NEXT, publish=True)
        self.file.unlink()
        self.file.mkdir()
        self.d.advance()
        self.expect(NEXT, wait=31)

    def test_intentional_clear_and_transient_truncation(self):
        self.start()
        self.expect(KEYS, publish=True)
        self.write("")
        self.d.advance(149)
        self.expect(KEYS, wait=1)
        self.write(BASE)
        self.d.advance(10)
        self.expect(KEYS)
        self.write("", atomic=True)
        self.d.advance(149)
        self.expect(KEYS, wait=1)
        self.write("")
        self.d.advance(1)
        self.expect(set(), publish=True)
        self.write(NEW)
        self.d.advance()
        self.expect(NEXT, publish=True)

    def test_confirmation_belongs_to_exact_text(self):
        self.start()
        self.expect(KEYS, publish=True)
        self.write("menu root \n")
        self.d.advance(100)
        # Same byte count, same names, different contents. The editor is still saving.
        self.write("menu root\t\n", atomic=True)
        self.d.advance(100)
        self.expect(KEYS, wait=50)
        self.write("menu root\t\n# editor is still writing\n")
        self.d.advance(100)
        self.expect(KEYS, wait=50)
        self.write("menu root\nipc media.next\n")
        self.d.advance(149)
        self.expect(KEYS, wait=1)
        self.d.advance(1)
        self.expect({"menu.root", "ipc.media.next"}, publish=True)

    def test_unreadable_interval_breaks_confirmation(self):
        self.start()
        self.expect(KEYS, publish=True)
        self.write("audio raise\n")
        self.d.advance(140)
        self.file.unlink()
        self.d.advance(11)
        self.expect(KEYS, wait=239)
        self.write("audio raise\n")
        self.d.advance(149)
        self.expect(KEYS, wait=1)
        self.d.advance(1)
        self.expect({"audio.raise"}, publish=True)

    def test_retry_is_not_a_confirmation(self):
        self.start()
        self.expect(KEYS, publish=True)
        self.write("menu root\n")
        self.d.advance(100)
        shutil.rmtree(self.file.parent)
        self.d.advance()
        self.expect(KEYS, wait=250)
        # The replacement has the same partial contents as the lost file.
        # They must settle again, even though the retry itself was a timer.
        self.write("menu root\n")
        self.d.advance(250)
        self.expect(KEYS, wait=150)
        self.d.advance(150)
        self.expect({"menu.root"}, publish=True)

    def timer_before_notification(self):
        # A write has landed, but the event loop dispatches the timer first.
        self.assertIsNotNone(self.d.due)
        self.d.now, self.d.due = self.d.due, None
        self.d.service.update("timer")

    def test_timer_sees_a_different_candidate_before_its_event(self):
        self.start()
        self.expect(KEYS, publish=True)
        self.write("menu root\n")
        self.d.advance(149)
        self.expect(KEYS, wait=1)
        self.write("audio raise\n", atomic=True)
        self.timer_before_notification()
        self.d.advance(149)
        self.expect(KEYS, wait=1)
        self.d.advance(1)
        self.expect({"audio.raise"}, publish=True)

    def test_confirm_reads_again_even_without_a_notification(self):
        self.start()
        self.expect(KEYS, publish=True)
        self.write("")
        self.d.advance(149)
        self.expect(KEYS, wait=1)
        self.write(NEW)
        self.timer_before_notification()
        self.d.advance()
        self.expect(NEXT, publish=True)

    def test_swap_completed_in_one_event_batch(self):
        self.start()
        self.expect(KEYS, publish=True)
        self.file.parent.rename(self.file.parent.with_name("unpacked"))
        self.write(BASE)
        self.d.advance()
        self.expect(KEYS)
        self.write(NEW)
        self.d.advance()
        self.expect(NEXT, publish=True)

    def test_watch_error_with_a_readable_file(self):
        watch = self.d.watch

        def unavailable():
            raise OSError("watch unavailable")

        self.d.watch = unavailable
        self.start()
        self.expect(set(), wait=250)
        self.d.watch = watch
        self.d.advance(250)
        self.expect(KEYS, publish=True)

    def test_generated_channel_swaps(self):
        # No dependence on the submitted parser or a previous trial's outcome.
        for seed in range(24):
            with self.subTest(seed=seed):
                if seed:
                    self.new_session()
                rng = random.Random(seed)
                self.d.settle_ms = quiet = rng.randint(12, 97)
                self.d.fast_ms = retry = rng.randint(20, 120)
                routes = [("menu", "root"), ("audio", "raise")]
                kinds = ("ipc", "menu", "panel", "panelAt", "brightness")
                for n in range(rng.randint(1, 9)):
                    routes.append((rng.choice(kinds), f"item.{seed}.{n}"))
                live = {".".join(pair) for pair in routes}
                self.start("".join(f"{a} {b}\n" for a, b in routes))
                self.expect(live, publish=True)
                if rng.randrange(2):
                    self.file.parent.rename(self.file.parent.with_name("backup"))
                else:
                    shutil.rmtree(self.file.parent)
                self.d.advance()
                self.expect(live, wait=retry)

                routes.append((rng.choice(kinds), f"plugin.{seed}"))
                rng.shuffle(routes)
                expanded = {".".join(pair) for pair in routes}
                self.write("".join(f"{a} {b}\n" for a, b in routes), atomic=True)
                self.d.advance(retry)
                self.expect(expanded, publish=True)

                self.write("")
                self.d.advance(rng.randrange(1, quiet))
                chosen = rng.sample(routes, rng.randrange(1, len(routes)))
                text = "".join(f"{a}\t{b}\n" for a, b in chosen)
                self.write(text, atomic=bool(rng.randrange(2)))
                self.d.advance(quiet - 1)
                self.expect(expanded, wait=1)
                self.write(text)
                self.d.advance(1)
                self.expect({".".join(pair) for pair in chosen}, publish=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
