"""Exercise actual Linux pipes. The marker synchronizes signal installation."""
from pathlib import Path
import random
import signal
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, "/app")
from repair import collect


def unavailable():
    raise OSError("helper unavailable")


def forbidden(*args):
    raise AssertionError("unexpected invocation")


collect(forbidden, lambda: True, forbidden)
collect(unavailable, lambda: False, forbidden)

HELPER = r"""
import os, signal, sys, time
from pathlib import Path
root = Path(sys.argv[1])
mode = sys.argv[2]
def term(*args):
    (root/'term').touch()
    if mode != 'stubborn':
        time.sleep(.06)
        sys.exit(0)
signal.signal(signal.SIGTERM, term)
if mode == 'exit':
    (root/'ready').touch()
with (root/'stream').open('rb') as f:
    while block := f.read(2039):
        view = memoryview(block)
        while view:
            view = view[os.write(1, view):]
if mode == 'exit':
    # Force a read boundary AFTER a valid-looking suffix, before the LF.
    # FIONREAD counts bytes still in this Linux pipe, not time spent waiting.
    import array, fcntl, termios
    os.write(1, b'garbageNPU 077\r')
    left = array.array('i', [1])
    while left[0]:
        fcntl.ioctl(1, termios.FIONREAD, left, True)
        if left[0]:
            time.sleep(.002)
    os.write(1, b'\nNPU 7\nNPU 4')
    sys.exit(0)
if mode == 'eof':
    os.close(1)
# Non-streaming fixtures fit in the pipe. Publish readiness after
# writing so a startup cancellation cannot race the first write.
(root/'ready').touch()
while True:
    signal.pause()
"""


def exercise(mode, data, expected):
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        (root / "stream").write_bytes(data)
        initial_threads = set(threading.enumerate())
        children, seen = [], []
        t0 = None
        stop = False
        probes = []

        def spawn():
            nonlocal t0, stop
            assert not children
            p = subprocess.Popen([sys.executable, "-I", "-c", HELPER, d, mode],
                                 stdout=subprocess.PIPE)
            children.append(p)
            while not (root / "ready").exists():
                assert p.poll() is None
                time.sleep(.002)
            t0 = time.monotonic()
            stop = mode == "startup"
            return p

        def stopped():
            if t0 and mode in ("silent", "partial", "stubborn"):
                elapsed = time.monotonic() - t0
                if mode == "silent":
                    probes.append(elapsed)
                return elapsed >= .15
            return stop

        def emit(n):
            nonlocal stop
            assert type(n) is int and not stopped(), (mode, n)
            seen.append(n)
            if mode == "broken":
                raise BrokenPipeError
            if mode == "error":
                raise LookupError("widget removed")
            if mode == "stop":
                stop = True

        def overdue(*_):
            raise TimeoutError(mode)

        signal.signal(signal.SIGALRM, overdue)
        signal.alarm(4)
        try:
            try:
                collect(spawn, stopped, emit)
            except LookupError as exc:
                assert mode == "error" and str(exc) == "widget removed"
            else:
                assert mode != "error", "observer error swallowed"
            assert len(children) == 1
            p = children[0]
            assert p.returncode is not None and p.stdout.closed, (mode, "not reaped or closed")
            assert seen == expected, (mode, seen[:16], expected[:16])
            if mode != "exit":
                assert (root / "term").exists(), (mode, "no graceful shutdown")
                assert p.returncode == (-signal.SIGKILL if mode == "stubborn" else 0)
                elapsed = time.monotonic() - t0
                assert elapsed < 1.15 + (0.15 if mode in ("silent", "partial", "stubborn") else 0)
                if mode == "silent":
                    # Allow scheduling slack on a shared runner. Check
                    # the gap, independent of how long cleanup takes.
                    assert probes and probes[-1] >= .15
                    assert max(b-a for a, b in zip([0]+probes, probes)) < .22
                if mode == "stubborn":
                    assert elapsed >= .24, "skipped grace period"
            assert not set(threading.enumerate()) - initial_threads
        finally:
            signal.alarm(0)
            for p in children:
                if p.poll() is None:
                    p.kill()
                p.wait()
                if not p.stdout.closed:
                    p.stdout.close()


exercise("startup", b"NPU 43\n", [])
exercise("silent", b"", [])
exercise("partial", b"NPU 19\nNPU 8", [19])
exercise("stubborn", b"x", [])
exercise("eof", b"NPU 33\nNPU 9", [33])
for reason in ("stop", "broken", "error"):
    exercise(reason, b"NPU 22\nNPU 55\n", [22])
rng = random.Random(901)
for size in (1, 29, 1200):
    values = [rng.randrange(101) for _ in range(size)] + [0, 100, 100]
    junk = (b"junk\n NPU 37\n\tNPU 19\nNPU 101\nNPU 0001\nNPU 9 \nNPU +4\nNPU  2\nNPU 1\xff\n"
            + b"x" * (2**20-4) + b"NPU 77\n")
    valid = b"".join(b"NPU %03d\r\n" % n for n in values)
    exercise("exit", junk + valid, values + [7])
