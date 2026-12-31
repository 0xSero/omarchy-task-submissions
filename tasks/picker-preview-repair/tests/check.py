import fcntl
import os
from pathlib import Path
from random import Random
from select import select
import struct
import subprocess as sp
import sys
import tempfile
import unittest
import zlib

sys.path.insert(0, "/app")
from catalog import Catalog


def paint(path, rgb, stamp):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    # Level 0 makes all versions the same length.
    header = struct.pack(">IIBBBBB", 160, 90, 8, 2, 0, 0, 0)
    scan = b"\x00" + rgb * 80 + rgb[::-1] * 80
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                     + chunk(b"IDAT", zlib.compress(scan * 90, 0)) + chunk(b"IEND", b""))
    os.utime(path, ns=(stamp, stamp))


def snapshot(path):
    stat = path.stat()
    return stat.st_ino, stat.st_mtime_ns, path.read_bytes()


def pixels(jpg):
    # Treat a decoder warning as a failure, even when it produced a full frame.
    return sp.check_output(["djpeg", "-pnm", jpg], stderr=sp.PIPE)


class Picker(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="selector qa ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.dir = self.root / "Themes [春]"
        self.dir.mkdir()
        os.environ["XDG_CACHE_HOME"] = str(self.root / "cache dir")
        self.trace = self.root / "trace"
        self.trace.touch()
        self.env = dict(os.environ, PATH="/tests:" + os.environ["PATH"], TRACE=str(self.trace),
                        FAULT_IMAGE="", FAULT="", GATE=str(self.root))
        self.stamp = 1_750_000_000_123_456_000

    def plan(self, seed=8, count=1, directory=None):
        rng = Random(seed)
        directory = directory or self.dir
        for stem in rng.sample(["Snow day", "B&W", "風 2", "a.*", "L'été", "-sea"], count):
            paint(directory / f"{stem}.png", rng.randbytes(3), self.stamp + rng.randrange(900))
        return [(Path(src), Path(dst)) for src, dst in Catalog(directory).build()]

    def calls(self):
        return [Path(name) for name in self.trace.read_text().splitlines()]

    def command(self, lazy=False, directory=None):
        args = [sys.executable, "/app/picker.py", "--print-rows"]
        if lazy:
            args.append("--lazy-thumbnails")
        return [*args, directory or self.dir]

    def menu(self, rows, lazy=False, directory=None):
        actual = sp.check_output(self.command(lazy, directory), env=self.env, timeout=5)
        self.assertEqual(actual, self.tsv(rows))

    def tsv(self, rows):
        return "".join(f"{a}\t{b}\n" for a, b in rows).encode()

    def verify_pixels(self, src, target):
        reference = self.root / "expected.jpg"
        sp.run(["/app/render-preview", src, reference], check=True)
        self.assertEqual(pixels(target), pixels(reference), src.name)

    def test_generated_damage(self):
        for seed, count in [(17, 3), (998, 6), (43, 4)]:
            with self.subTest(seed=seed):
                self.trace.write_bytes(b"")
                self.dir = self.root / f"Set {seed}"
                self.dir.mkdir()
                rows = self.plan(seed, count)
                self.menu(rows)
                self.assertCountEqual(self.calls(), [src for src, _ in rows])
                before = {p: snapshot(p) for row in rows for p in row}
                catalog = Catalog(self.dir).path
                saved = snapshot(catalog)
                damaged = Random(seed).sample(rows, count - 1)
                for i, (_, dst) in enumerate(damaged):
                    if i % 4 == 0:
                        dst.write_bytes(b"")
                    elif i % 4 == 1:
                        dst.write_bytes(dst.read_bytes()[:-2])
                    elif i % 4 == 2:
                        dst.write_bytes(b"\xff\xd8invalid\xff\xd9")
                    else:
                        dst.unlink()
                self.trace.write_bytes(b"")
                self.menu([(a, a if (a, b) in damaged else b) for a, b in rows], lazy=True)
                self.assertFalse(self.calls())
                self.menu(rows)
                self.menu(rows, lazy=True)
                self.menu(rows)
                self.assertCountEqual(self.calls(), [a for a, _ in damaged])
                self.assertEqual(snapshot(catalog), saved)
                for row in rows:
                    src, dst = row
                    self.assertEqual(snapshot(src), before[src])
                    if row in damaged:
                        self.verify_pixels(src, dst)
                    else:
                        self.assertEqual(snapshot(dst), before[dst])

    def test_old_gaps_and_new_versions(self):
        self.menu([])
        rows = self.plan(22, 3)
        catalog = Catalog(self.dir)
        catalog.publish([rows[0], rows[2]])
        self.menu([(a, a) for a, _ in rows], lazy=True)
        self.assertEqual(catalog.path.read_bytes(), self.tsv(rows))
        self.assertFalse(self.calls())
        self.menu(rows)
        src, _ = rows[0]
        saved = [snapshot(t) for _, t in rows]
        paint(src, b"\x04\xc9\xde", self.stamp + 999)
        rows[-1][0].unlink()
        new = self.dir / "新 Theme.png"
        paint(new, b"\x9b\x21\x40", self.stamp)
        self.trace.write_bytes(b"")
        fresh = [(Path(s), Path(t)) for s, t in Catalog(self.dir).build()]
        self.menu(fresh)
        self.assertCountEqual(self.calls(), [src, new])
        self.assertEqual([snapshot(t) for _, t in rows], saved)
        self.verify_pixels(src, dict(fresh)[src])

    def test_retry_without_publishing_bad_output(self):
        rows = self.plan(2, 3)
        src, dst = rows[1]
        sentinel = dst.parent / "notes.keep"
        sentinel.write_bytes(b"untouched")
        self.env["FAULT_IMAGE"] = str(src)
        for fault in ("late-error", "torn", "empty"):
            with self.subTest(fault=fault):
                self.env["FAULT"] = fault
                self.trace.write_bytes(b"")
                self.menu(rows[:1] + rows[2:])
                self.assertEqual(self.calls().count(src), 1)
                self.assertEqual(dst.read_bytes() if dst.exists() else None,
                                 None if fault == "late-error" else b"prior damage")
                self.assertEqual(Catalog(self.dir).path.read_bytes(), self.tsv(rows))
                self.assertEqual(sentinel.read_bytes(), b"untouched")
                dst.write_bytes(b"prior damage")
        self.env["FAULT"] = ""
        self.menu(rows)
        self.verify_pixels(src, dst)
        allowed = {sentinel, Catalog(self.dir).path}
        for _, target in rows:
            allowed.update((target, Path(str(target) + ".lock")))
        self.assertFalse([f for f in set(dst.parent.iterdir()) - allowed if f.suffix != ".lock"])

    def start(self, command, **changes):
        p = sp.Popen(command, env=self.env | changes, stdout=sp.PIPE)
        self.addCleanup(self.stop, p)
        return p

    @staticmethod
    def stop(p):
        if p.poll() is None:
            p.kill()
        p.communicate()

    def test_preloader_rechecks_after_an_error(self):
        [(src, dst)] = self.plan()
        args = ["bash", "/app/thumbnail.sh", src, dst]
        dst.write_bytes(b"old bytes")
        self.env.update(FAULT_IMAGE=str(src), FAULT="late-error")
        self.assertNotEqual(sp.run(args, env=self.env, timeout=5).returncode, 0)
        self.assertEqual(dst.read_bytes(), b"old bytes")
        self.env["FAULT"] = ""
        sp.run(args, env=self.env, timeout=5, check=True)
        self.verify_pixels(src, dst)
        saved = snapshot(dst)
        sp.run(args, env=self.env, timeout=5, check=True)
        self.assertEqual(snapshot(dst), saved)
        self.assertEqual(self.calls(), [src, src])

    def test_paused_preloader(self):
        self.overlap(preload_first=True)

    def test_paused_menu(self):
        self.overlap(preload_first=False)

    def overlap(self, preload_first):
        [(src, dst)] = rows = self.plan()
        other = self.root / "Other"
        other.mkdir()
        neighbors = self.plan(37, 1, other)
        dst.write_bytes(b"old bytes")
        before = snapshot(dst)
        for name in ["ready", "go"]:
            os.mkfifo(self.root / name)
        ready = os.open(self.root / "ready", os.O_RDWR)
        release = os.open(self.root / "go", os.O_RDWR)
        self.addCleanup(os.close, ready)
        self.addCleanup(os.close, release)
        # No timing guesses. Hold the actual renderer between a partial and
        # complete write while exercising the interactive and eager readers.
        worker = ["bash", "/app/thumbnail.sh", src, dst]
        producer = self.start(worker if preload_first else self.command(),
                              FAULT_IMAGE=str(src), FAULT="pause")
        try:
            self.assertTrue(select([ready], [], [], 5)[0], "renderer did not start")
            self.assertEqual(snapshot(dst), before)
            with open(str(dst) + ".lock", "a") as lock:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            peer = self.start(self.command() if preload_first else worker)
            self.menu([(src, src)], lazy=True)
            self.menu(neighbors, directory=other)
            self.assertIsNone(peer.poll(), "eager read returned before the repair")
            self.assertEqual(snapshot(dst), before)
        finally:
            os.write(release, b"go\n")
        for process in (producer, peer):
            result = process.communicate(timeout=5)[0]
            self.assertEqual(process.returncode, 0)
            if process.args != worker:
                self.assertEqual(result, self.tsv(rows))
        self.assertCountEqual(self.calls(), [src, neighbors[0][0]])
        self.verify_pixels(src, dst)


if __name__ == "__main__":
    unittest.main(verbosity=2)
