"""Inject real atomic-write failures into a headless Quickshell desktop."""
from pathlib import Path
import secrets
import stat
import sys
from time import sleep
from unittest import TestCase, main

sys.path.insert(0, "/app/repro")
from desktop import shell, wait_for


def keys(rows):
    return [row["key"] for row in rows or []]


def failure_lines(desktop, offset):
    return [
        line for line in desktop.log.read_text()[offset:].splitlines()
        if ("write" in line.lower() or "save" in line.lower())
        and ("failed" in line.lower() or "error" in line.lower() or "could not" in line.lower())
    ]


class NotificationPersistence(TestCase):
    def test_identical_unsaved_payloads_survive_restart(self):
        unique = secrets.token_hex(5)
        with shell() as desktop:
            desktop.start()
            offset = len(desktop.log.read_text())
            desktop.store.chmod(0o500)
            try:
                desktop.receive(unique + "-live", "Build finished")
                desktop.receive(unique + "-history", "Earlier message")
                desktop.command("dismiss", unique + "-history")
                desktop.command("quiet", "true")
                desktop.flush()
                wait_for(lambda: len(failure_lines(desktop, offset)) >= 3,
                         "The three stores did not surface their write failures")
                self.assertEqual(desktop.read("live"), [])
                self.assertEqual(desktop.read("history"), [])
                self.assertEqual(desktop.read("quiet"), {"dnd": False})
                self.assertEqual(keys(desktop.inspect()["history"]), [unique + "-history"])
                sleep(0.6)
                settled = len(failure_lines(desktop, offset))
                sleep(0.8)
                self.assertEqual(len(failure_lines(desktop, offset)), settled, "Writes kept failing at idle")
            finally:
                desktop.store.chmod(0o700)

            # No content changes between the failed attempt and this flush.
            desktop.flush()
            wait_for(lambda: keys(desktop.read("live")) == [unique + "-live"]
                     and keys(desktop.read("history")) == [unique + "-history"]
                     and desktop.read("quiet") == {"dnd": True},
                     "The unchanged live, history or quiet payload did not reach disk")
            desktop.stop()
            desktop.start()
            restored = desktop.inspect()
            self.assertEqual(keys(restored["live"]), [unique + "-live"])
            self.assertEqual(keys(restored["history"]), [unique + "-history"])
            self.assertTrue(restored["dnd"])
            for name in ("live", "history", "quiet"):
                mode = (desktop.store / f"{name}.json").stat().st_mode
                self.assertEqual(mode & 0o077, 0, f"{name} state became group- or world-readable")

    def test_one_failed_store_does_not_block_others_or_discard_new_rows(self):
        unique = secrets.token_hex(5)
        with shell() as desktop:
            desktop.start()
            desktop.receive(unique + "-old", "An older row")
            desktop.command("dismiss", unique + "-old")
            desktop.flush()
            wait_for(lambda: keys(desktop.read("history")) == [unique + "-old"], "Seed history was not saved")
            history = desktop.store / "history.json"
            old = desktop.store / "old-history"
            history.rename(old)
            history.mkdir()
            offset = len(desktop.log.read_text())
            desktop.receive(unique + "-first", "First while storage was unavailable")
            desktop.command("dismiss", unique + "-first")
            desktop.receive(unique + "-visible", "A still-visible row")
            desktop.command("quiet", "true")
            desktop.flush()
            wait_for(lambda: failure_lines(desktop, offset), "History write did not fail")
            wait_for(lambda: keys(desktop.read("live")) == [unique + "-visible"]
                     and desktop.read("quiet") == {"dnd": True},
                     "A failure in history held up a healthy store")

            # Recovery sees a missing backing file. A new row arrives while
            # the failed store still has work pending, before its retry settles.
            history.rmdir()
            desktop.flush()
            desktop.receive(unique + "-latest", "Most recent")
            desktop.command("dismiss", unique + "-latest")
            expected = [unique + "-latest", unique + "-first", unique + "-old"]

            def recovered():
                desktop.flush()
                return keys(desktop.read("history")) == expected

            wait_for(recovered, "Recovery lost the newest history or reloaded stale state")
            self.assertEqual(keys(desktop.inspect()["history"]), expected)
            self.assertEqual(keys(desktop.read("live")), [unique + "-visible"])

    def test_transient_rows_and_clean_restart(self):
        with shell() as desktop:
            desktop.start()
            desktop.receive("ordinary", "ordinary")
            desktop.receive("transient", "temporary", transient=True)
            desktop.flush()
            wait_for(lambda: keys(desktop.read("live")) == ["ordinary"], "Live state saved a transient")
            desktop.stop()
            desktop.start()
            self.assertEqual(keys(desktop.inspect()["live"]), ["ordinary"])
            desktop.command("dismiss", "ordinary")
            desktop.flush()
            wait_for(lambda: keys(desktop.read("history")) == ["ordinary"], "Closing a restored row failed")
            self.assertEqual(desktop.read("live"), [])

    def test_clean_shutdown_with_a_failed_store(self):
        with shell() as desktop:
            desktop.start()
            desktop.store.chmod(0o500)
            offset = len(desktop.log.read_text())
            try:
                desktop.receive("pending", "pending")
                desktop.flush()
                wait_for(lambda: failure_lines(desktop, offset), "Unable to exercise failed shutdown write")
                desktop.stop()
                self.assertEqual(desktop.read("live"), [])
            finally:
                desktop.store.chmod(0o700)


if __name__ == "__main__":
    mode = Path("/app/notification/Persistence.qml").lstat().st_mode
    if not stat.S_ISREG(mode):
        raise SystemExit("The saved QML component must be a regular file")
    main(verbosity=2)
