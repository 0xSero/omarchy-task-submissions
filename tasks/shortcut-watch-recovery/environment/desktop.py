"""Headless shell adapter. Linux delivers the file events. Only time is virtual."""

import ctypes
import os
import struct

from shortcuts import ShortcutList

libc = ctypes.CDLL(None, use_errno=True)
libc.inotify_init1.argtypes = (ctypes.c_int,)
libc.inotify_add_watch.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_uint32)
HEADER = struct.Struct("=iIII")
# Attribute, close-write, move from/to, create, delete. Also watch the directory itself.
CHILD = 0x004 | 0x008 | 0x040 | 0x080 | 0x100 | 0x200
SELF = 0x400 | 0x800
ONLYDIR = 0x01000000


def checked(rc):
    if rc < 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))
    return rc


class Desktop:
    # Intervals in milliseconds. The shell can override these settings.
    fast_ms, fast_count, slow_ms, settle_ms = 250, 20, 2000, 150

    def __init__(self, path):
        self.path = path
        self._fd = None
        self.now = 0
        self.due = None
        self.active = frozenset()
        self.history = []
        self.service = ShortcutList(self)

    def __enter__(self):
        self.service.update("start")
        return self

    def __exit__(self, *_):
        self.close()

    def close(self):
        if self._fd is not None:
            os.close(self._fd)
            self._fd = None

    def watch(self):
        """Replace the directory subscription. The change listener is edge driven."""
        fd = checked(libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC))
        try:
            checked(libc.inotify_add_watch(fd, os.fsencode(self.path.parent),
                                           CHILD | SELF | ONLYDIR))
        except OSError:
            os.close(fd)
            raise
        self.close()
        self._fd = fd

    def read(self):
        return self.path.read_bytes().decode("utf-8")

    def publish(self, names):
        """Replace the registrations. Even re-publishing the same set is observable."""
        self.active = frozenset(names)
        self.history.append((self.now, self.active))

    def later(self, delay):
        """Replace the one-shot timer, or cancel with None."""
        if delay is not None and (not isinstance(delay, int) or delay <= 0):
            raise ValueError("expected a positive delay in ms")
        self.due = None if delay is None else self.now + delay

    def _dirty(self):
        changed = False
        while self._fd is not None:
            try:
                data = os.read(self._fd, 65536)
            except BlockingIOError:
                break
            pos = 0
            while pos < len(data):
                _, _, _, size = HEADER.unpack_from(data, pos)
                pos += HEADER.size
                name = data[pos:pos + size].rstrip(b"\0")
                pos += size
                # Self events, watch invalidation and queue overflow carry no name.
                if not name or name == os.fsencode(self.path.name):
                    changed = True
        return changed

    def advance(self, ms=0):
        """Drain kernel batches at the current instant, then dispatch due timers."""
        end = self.now + ms
        while True:
            if self._dirty():
                self.service.update("change")
            elif self.due is not None and self.due <= end:
                self.now, self.due = self.due, None
                self.service.update("timer")
            else:
                self.now = end
                return
