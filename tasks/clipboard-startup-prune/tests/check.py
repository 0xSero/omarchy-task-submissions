"""Replay fixed clipboard histories with real file replacements and a second process."""

import copy
import json
import os
import select
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

APP = Path("/app")
sys.path.insert(0, str(APP))
from history import History
from store import Store, locked, replace


def text(value):
    return {"type": "text", "text": value}


def exists(row):
    return Path(row["path"]).is_file()


class Clipboard(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="Omarchy test ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = Store(self.root)
        self.store.save([])
        self.store.writes.clear()

    def disk(self):
        return json.loads(self.store.history.read_bytes())

    def run_job(self, entries):
        result = subprocess.run([sys.executable, APP / "prune.py", self.root],
                                input=json.dumps(entries), text=True, capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_startup_merges_once_and_ignores_late_loads(self):
        s = self.store
        old = s.capture(b"older")
        saved = [text("one\n"), old, text("one"), text("last")]
        s.save(saved)
        s.writes.clear()
        original_inode = s.history.stat().st_ino
        panel = History(s, 4)
        image = s.capture(b"screenshot")
        burst = [text("one"), image, text("two"), text("one")]
        untouched = copy.deepcopy((saved, burst))
        for row in burst:
            panel.capture(row)
            self.assertEqual((panel.rows, s.writes, s.jobs), ([], [], []))
            self.assertEqual(s.history.stat().st_ino, original_inode)
            self.assertEqual(self.disk(), saved)

        panel.loaded(saved)
        panel.loaded([text("outdated load callback")])
        expected = [text("one"), text("two"), image, text("one\n")]
        self.assertEqual(panel.rows, expected)
        self.assertEqual(self.disk(), expected)
        self.assertEqual(s.writes, [expected])
        self.assertEqual(list(map(json.loads, s.jobs)), [[old]])
        self.assertEqual((saved, burst), untouched)
        self.assertTrue(exists(old), "the shell must defer cleanup")
        self.run_job(json.loads(s.jobs[0]))
        self.assertFalse(exists(old))
        self.assertTrue(exists(image))

    def test_generation_and_recency_are_independent(self):
        s = self.store
        (self.root / ".clipboard-gen").write_text("8")
        late = s.capture(b"A")
        fresh = s.capture(b"A")
        panel = History(s, 3)
        incoming = [fresh, text("B"), text(late["path"]), text("C"), late]
        before = copy.deepcopy(incoming)
        for row in incoming:
            panel.capture(row)
        panel.loaded([])
        expected = [fresh, text("C"), text(late["path"])]
        self.assertEqual(self.disk(), expected)
        self.assertEqual(s.jobs, [])
        self.assertEqual(incoming, before)
        panel.capture(text("B"))
        panel.capture(late)
        self.assertEqual(panel.rows, [fresh, text("B"), text("C")])
        self.assertEqual(s.jobs, [])
        panel.clear()
        self.assertEqual(self.disk(), [])
        self.assertEqual(list(map(json.loads, s.jobs)), [[fresh]])
        self.run_job([fresh])
        self.assertFalse(exists(fresh))

    def test_no_write_when_batch_returns_to_original_rows(self):
        s = self.store
        saved = [text("retained")]
        s.save(saved)
        s.writes.clear()
        panel = History(s, 1)
        a = s.capture(b"temporary")
        b = s.capture(b"temporary")
        for row in [b, a, *saved]:
            panel.capture(row)
        panel.loaded(saved)
        panel.capture(text("retained"))
        self.assertEqual(s.writes, [])
        self.assertEqual(list(map(json.loads, s.jobs)), [[b]])
        self.assertTrue(exists(b))

    def test_late_delivery_does_not_downgrade_saved_image(self):
        s = self.store
        stale = s.capture(b"screen")
        current = s.capture(b"screen")
        del stale["gen"]
        saved = [text("desk"), current]
        s.save(saved)
        s.writes.clear()
        panel = History(s, 2)
        panel.capture(stale)
        panel.loaded(saved)
        self.assertEqual(self.disk(), [current, text("desk")])
        amended = dict(current, capturedAt="Friday 10:00")
        panel.capture(amended)
        self.assertEqual(self.disk(), [amended, text("desk")])
        self.assertEqual(s.jobs, [])

    def test_zero_limit_and_plain_load(self):
        s = self.store
        panel = History(s, 0)
        x, y = s.capture(b"x"), s.capture(b"y")
        panel.capture(x)
        panel.capture(y)
        panel.loaded([])
        panel.clear()
        self.assertEqual(panel.rows, [])
        self.assertEqual(s.writes, [])
        self.assertEqual(len(s.jobs), 1)
        self.assertCountEqual(json.loads(s.jobs[0]), [x, y])
        s.jobs.clear()
        panel = History(s, 2)
        s.save([x, y])
        s.writes.clear()
        panel.loaded([x, y])
        self.assertEqual(s.writes, [])
        self.assertEqual(s.jobs, [])
        panel.clear()
        self.assertEqual(s.writes, [[]])
        self.assertEqual(len(s.jobs), 1)
        self.assertCountEqual(json.loads(s.jobs[0]), [x, y])

    def test_publication_precedes_cleanup(self):
        s = self.store
        a, b = s.capture(b"a"), s.capture(b"b")
        s.save([a, b])
        panel = History(s, 2)
        panel.loaded([a, b])
        snapshots = []
        s.defer = lambda entries: snapshots.append((self.disk(), list(entries)))
        panel.capture(text("today"))
        panel.clear()
        panel.clear()
        self.assertEqual(snapshots, [([text("today"), a], [b]), ([], [a])])
        self.assertTrue(exists(a) and exists(b))

    def test_detached_job_runs_twice_after_recapture(self):
        s = self.store
        old = s.capture(b"same bytes")
        other = s.capture(b"retired")
        keep = s.capture(b"referenced again")
        untouched = s.capture(b"outside the batch")
        s.save([keep])
        new = s.capture(b"same bytes")
        self.assertEqual(old["path"], new["path"])
        self.assertNotEqual(old["inode"], new["inode"])
        for _ in range(2):
            self.run_job([old, keep, other])
            self.assertTrue(exists(new) and exists(keep) and exists(untouched))
            self.assertFalse(exists(other))
            self.assertEqual(self.disk(), [keep])

    def test_recycled_inode_and_replaced_file_are_different_captures(self):
        s = self.store
        old = s.capture(b"identical pixels")
        s.capture(b"identical pixels")
        current = s.capture(b"identical pixels")
        # Model an allocator reusing the first inode without relying on
        # the host filesystem to choose a particular number.
        retired = dict(old, inode=current["inode"])
        original = s.capture(b"restored from backup")
        restored = Path(original["path"])
        replace(restored, restored.read_bytes())
        self.assertNotEqual(str(restored.stat().st_ino), original["inode"])
        remove = s.capture(b"safe to retire")
        s.capture(b"unrelated later capture")
        self.run_job([retired, original, remove])
        self.assertTrue(exists(current), "recycled inode, different capture number")
        self.assertTrue(exists(original), "same capture number, different inode")
        self.assertFalse(exists(remove), "a later unrelated capture must not block cleanup")

    def test_partly_completed_batch_after_history_restore(self):
        s = self.store
        gone, live, retired = [s.capture(data) for data in (b"A", b"B", b"C")]
        self.run_job([gone])
        self.assertFalse(exists(gone))
        # An older history can reference an image without its capture metadata.
        # A copied path is plain text and does not keep the corresponding file alive.
        saved = [{"type": "image", "path": live["path"]}, text(retired["path"])]
        s.save(saved)
        self.run_job([gone, live, retired])
        self.assertTrue(exists(live))
        self.assertFalse(exists(retired))
        self.assertEqual(self.disk(), saved)

    def test_unknown_history_defers_deletion(self):
        entry = self.store.capture(b"maybe in use")
        for raw in [b"{", b"{}", None]:
            if raw is None:
                self.store.history.unlink()
            else:
                self.store.history.write_bytes(raw)
            self.run_job([entry])
            self.assertTrue(exists(entry))

    def test_cache_cleared_before_detached_job_starts(self):
        s = self.store
        retired = s.capture(b"old screenshot")
        s.save([text("still here")])
        before = s.history.read_bytes()
        shutil.rmtree(s.images)
        self.run_job([retired])
        self.assertFalse(s.images.exists(), "a late job recreated the cache")
        self.assertEqual(s.history.read_bytes(), before)

    def test_only_retire_owned_regular_images(self):
        s = self.store
        legacy = s.capture(b"old version")
        payload = Path(legacy["path"]).read_bytes()
        del legacy["inode"]
        unnumbered = s.capture(b"missing generation")
        del unnumbered["gen"]
        outside = self.root / ("a" * 64 + ".png")
        outside.write_bytes(payload)
        note = s.images / "notes.png"
        note.write_bytes(payload)
        link = s.images / ("b" * 64 + ".png")
        link.symlink_to(outside)
        folder = s.images / ("c" * 64 + ".png")
        folder.mkdir()
        unrelated = [s.images / (stem * 64 + ".png") for stem in ("D", "x")]
        unrelated.append(folder / ("e" * 64 + ".png"))
        for path in unrelated:
            path.write_bytes(payload)
        # A previously regular file can be replaced by a link to the very
        # same inode. Following the link would make its identity appear valid.
        paths = [outside, note, link, folder, *unrelated]
        entries = [dict(legacy, path=str(p), inode=str(p.stat().st_ino)) for p in paths]
        owned = s.capture(b"owned")
        self.run_job([legacy, unnumbered, *entries, owned])
        self.assertTrue(exists(unnumbered))
        self.assertFalse(exists(owned))
        self.assertTrue(exists(legacy) and link.is_symlink() and folder.is_dir())
        self.assertTrue(outside.is_file(), "removed a file outside the cache")
        self.assertEqual(outside.read_bytes(), payload)
        for path in [note, *unrelated]:
            self.assertTrue(path.is_file(), path)
            self.assertEqual(path.read_bytes(), payload)

    def test_writer_wins_before_worker_enters_critical_section(self):
        s = self.store
        first, restored, retired, moved = [s.capture(b) for b in (b"A", b"B", b"C", b"D")]
        # One writer is still committing. A pipe signals the worker's first
        # lock attempt, so the replacement lands after any premature checks.
        with tempfile.TemporaryFile() as batch:
            batch.write(json.dumps([first, restored, retired, moved]).encode())
            batch.seek(0)
            read_fd, write_fd = os.pipe()
            self.addCleanup(os.close, read_fd)
            with locked(s.images):
                cmd = [sys.executable, "-I", Path(__file__).with_name("observe.py"),
                       APP / "prune.py", self.root, str(write_fd)]
                try:
                    proc = subprocess.Popen(cmd, stdin=batch, pass_fds=(write_fd,))
                finally:
                    os.close(write_fd)
                self.addCleanup(proc.wait, timeout=5)
                self.addCleanup(proc.kill)
                ready, _, _ = select.select([read_fd], [], [], 5)
                self.assertTrue(ready, "worker failed to approach the lock")
                self.assertEqual(os.read(read_fd, 1), b"L", "worker bypassed capture lock")
                latest = s.capture_locked(b"A")
                # Restoring from backup retains the header but changes the inode.
                image = Path(moved["path"])
                replace(image, image.read_bytes())
                replace(s.history, json.dumps([restored]).encode())
            self.assertEqual(proc.wait(timeout=5), 0)
            self.assertNotIn(b"U", os.read(read_fd, 1024), "unlink outside exclusive lock")
            self.assertTrue(exists(latest), "the new capture disappeared")
            self.assertTrue(exists(moved), "identity sampled before the lock")
            self.assertTrue(exists(restored), "history sampled before the lock")
            self.assertFalse(exists(retired), "job skipped an unrelated eviction")


if __name__ == "__main__":
    unittest.main(verbosity=2)
