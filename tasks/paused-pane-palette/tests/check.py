"""Drive the public line protocol and observe real PTYs, tmux and the hook."""
import base64
import json
import os
from pathlib import Path
import select
import subprocess as sp
import tempfile
import termios
from time import monotonic
import tty
import unittest


def palette(n, seed=12):
    return b"".join(b"\x1b]4;%d;#%06x\x07" % (i % 256, (seed + i*7331) % 2**24)
                    for i in range(n))


FOOT = b"\x1b]11;[84]#344556\x07"


class Pane:
    def __init__(self):
        self.master, self.slave = os.openpty()
        tty.setraw(self.slave)
        self.path = os.ttyname(self.slave)
        self.attrs = termios.tcgetattr(self.slave)
        os.set_blocking(self.slave, False)

    def close(self):
        for fd in (self.master, self.slave):
            if fd is not None:
                os.close(fd)
        self.master = self.slave = None

    def stop(self):
        termios.tcflow(self.slave, termios.TCOOFF)

    def resume(self):
        termios.tcflow(self.slave, termios.TCOON)

    def fill(self):
        written = 0
        while written < 2**20:
            try:
                written += os.write(self.slave, b"q" * 8192)
            except BlockingIOError:
                return b"q" * written
        raise RuntimeError("Test PTY did not fill")

    def read(self, count):
        end = monotonic() + 4
        parts = []
        while count:
            if not select.select([self.master], [], [], max(0, end-monotonic()))[0]:
                raise AssertionError(f"{self.path} still missing {count} bytes")
            data = os.read(self.master, min(count, 8192))
            if not data:
                raise AssertionError("unexpected end of terminal stream")
            parts.append(data)
            count -= len(data)
        return b"".join(parts)


class Switches(unittest.TestCase):
    maxDiff = 220

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.mux = ["tmux", "-S", str(root/"s")]
        sp.run(self.mux + ["-f", "/dev/null", "new-session", "-d", "read -r value"], check=True)
        self.addCleanup(sp.run, self.mux + ["kill-server"], check=False)
        sp.run(self.mux + ["set-environment", "-g", "COLORFGBG", "before"], check=True)
        hook = root/"after"
        hook.write_text("""#!/bin/sh
set -eu
color=$(tmux -S "$THEME_SOCKET" show-environment -g COLORFGBG)
printf '%s %s\\n' "$1" "$color" >>"$TRACE"
test "$1" != reject
""")
        hook.chmod(0o700)
        self.trace = root/"trace"
        self.trace.touch()
        self.frames = []
        self.expected = "COLORFGBG=before"
        env = dict(os.environ, THEME_SOCKET=self.mux[-1], THEME_HOOK=str(hook), TRACE=str(self.trace))
        self.p = sp.Popen(["/tmp/worker"], stdin=sp.PIPE, stdout=sp.PIPE, env=env)
        self.addCleanup(self.shutdown)
        self.panes = []

    def shutdown(self):
        self.p.kill()
        self.p.wait(2)
        self.p.stdin.close()
        self.p.stdout.close()

    def pane(self):
        p = Pane()
        self.addCleanup(p.close)
        self.panes.append(p)
        return p

    def send(self, name, data, mux=(), foot=(), light=False):
        self.name, self.light = name, light
        line = dict(Name=name, Light=light, Palette=base64.b64encode(data).decode(),
                    Tail=base64.b64encode(FOOT).decode(),
                    Tmux=[p.path for p in mux], Foot=[p.path for p in foot])
        self.p.stdin.write(json.dumps(line).encode() + b"\n")
        self.p.stdin.flush()

    def receive(self, pane, expected):
        data = pane.read(len(expected))
        self.assertTrue(data == expected, f"wrong or repeated bytes at {pane.path}")

    def quiet(self, *panes):
        readable = select.select([p.master for p in panes], [], [], 0)[0]
        self.assertFalse(readable, "duplicate, stale or forced output")

    def state(self):
        self.assertEqual(sp.check_output(self.mux + ["show-environment", "-g", "COLORFGBG"],
                                         text=True).strip(), self.expected)
        self.assertEqual(self.trace.read_text().splitlines(), self.frames)

    def pending(self):
        self.state()
        self.assertFalse(select.select([self.p.stdout], [], [], 0)[0], "early completion")

    def complete(self, expire=False):
        if expire:
            self.p.stdin.write(b"expire\n")
            self.p.stdin.flush()
        self.assertTrue(select.select([self.p.stdout], [], [], 4)[0], "switch did not finish")
        status = "error" if self.name == "reject" else "ok"
        self.assertEqual(self.p.stdout.readline(), f"{status} {self.name}\n".encode())
        self.expected = "COLORFGBG=" + ("0;15" if self.light else "15;0")
        self.frames.append(f"{self.name} {self.expected}")
        self.state()
        paths = set()
        for pane in self.panes:
            if pane.slave is not None:
                paths.add(pane.path)
                self.assertEqual(termios.tcgetattr(pane.slave), pane.attrs)
        for fd in Path(f"/proc/{self.p.pid}/fd").iterdir():
            try:
                self.assertNotIn(os.readlink(fd), paths, "terminal handle retained")
            except FileNotFoundError:
                pass

    def test_stopped_in_both_lists(self):
        freeze, a, b, slow = (self.pane() for _ in range(4))
        freeze.stop()
        slow.stop()
        data = palette(120)
        self.send("iris", data, [freeze, a], [slow, b])
        self.receive(a, data)
        self.receive(b, data + FOOT)
        self.pending()
        self.complete(expire=True)
        self.quiet(freeze, a, b, slow)
        for pane in (freeze, slow):
            with self.assertRaises(BlockingIOError):
                os.write(pane.slave, b"still stopped?")
            pane.resume()
        fresh = palette(22, 900)
        self.send("linen", fresh, [slow, b], [freeze, a], light=True)
        self.complete()
        for pane in (freeze, a, slow, b):
            self.receive(pane, fresh + (FOOT if pane in (freeze, a) else b""))
        self.quiet(freeze, a, b, slow)

    def test_recovery_and_short_writes(self):
        packed, held, witness = (self.pane() for _ in range(3))
        prior = packed.fill()
        held.stop()
        data = palette(11439)
        self.send("ridge", data, [packed, held], [witness])
        self.receive(witness, data + FOOT)
        self.pending()
        held.resume()
        self.receive(held, data)
        self.pending()
        self.receive(packed, prior + data)
        self.complete()
        self.quiet(packed, held, witness)

    def test_expire_mid_frame(self):
        slow, fast = self.pane(), self.pane()
        data = palette(17411, 36)
        self.send("rain", data, [fast], [slow])
        prefix = slow.read(512)
        slow.stop()
        self.receive(fast, data)
        self.pending()
        self.complete(expire=True)
        slow.resume()
        # Fence queued bytes with a fresh switch. Any accepted prefix is fine.
        mark = b"\x1b]10;#deff97\x07"
        self.send("sun", mark, [slow], light=True)
        end = monotonic() + 4
        while mark not in prefix:
            self.assertTrue(select.select([slow.master], [], [], max(0, end-monotonic()))[0])
            prefix += os.read(slow.master, 8192)
            self.assertLess(len(prefix), len(data))
        self.assertTrue(prefix.endswith(mark) and data.startswith(prefix[:-len(mark)]))
        self.complete()
        self.quiet(slow, fast)

    def test_retire_during_delivery(self):
        a, b = self.pane(), self.pane()
        a.stop()
        data = palette(37)
        self.send("cliff", data, [a, b])
        self.receive(b, data)
        self.pending()
        a.close()
        self.complete()
        self.quiet(b)

    def test_discovery_overlap(self):
        a, b, gone = self.pane(), self.pane(), self.pane()
        gone.close()
        data = palette(71)
        self.send("mist", data, [gone, a, b, b], [a, a, gone])
        self.complete()
        self.receive(a, data + FOOT)
        self.receive(b, data)
        self.quiet(a, b)

    def test_finalization(self):
        self.send("reject", b"", light=True)
        self.complete()
        self.send("night", b"")
        self.complete()


if __name__ == "__main__":
    unittest.main(verbosity=2)
