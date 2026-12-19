"""Black-box checks against the supplied radio and graph."""
import sys
import unittest
from itertools import product

sys.path.insert(0, "/app")
from graph import ACTIVE, ERROR, IDLE, Graph, Radio
from headset import Headset

ORDERS = [("mic", "speaker"), ("speaker", "mic")]


class Calls(unittest.TestCase):
    def setUp(self):
        self.r = Radio()
        self.g = Graph()
        self.h = Headset(self.r, "buds", self.g)
        self.t = self.h.transport

    def check_call(self, handle, state, *nodes):
        self.assertIs(self.h.transport, self.t)
        self.assertEqual(self.t.handle, handle)
        self.assertEqual(self.r.handles, {handle: "buds"})
        self.assertEqual(self.g.profile, "hfp")
        self.assertEqual(self.g.state, state)
        self.assertEqual(self.g.attached, set(nodes))
        for node in nodes:
            self.assertEqual(node.state, {IDLE: "waiting", ACTIVE: "running", ERROR: "error"}[state])

    def idle(self, *nodes):
        self.assertIs(self.h.transport, self.t)
        self.assertIsNone(self.t.handle)
        self.assertEqual(self.g.profile, "a2dp")
        self.assertEqual(self.g.state, IDLE)
        self.assertFalse(self.r.handles)
        self.assertFalse(self.g.attached)
        for node in nodes:
            self.assertEqual(node.state, "stopped")

    def no_faults(self):
        self.assertFalse([e for e in self.g.events if e[0] == "fault" or e == ("state", ERROR)])

    def test_consecutive_calls_on_one_connection(self):
        expected = []
        for index, (first, second) in enumerate(ORDERS * 3, 1):
            a = self.h.acquire(first)
            handle = self.t.handle
            self.assertEqual(a.role, first)
            self.check_call(handle, IDLE, a)
            b = self.h.acquire(second)
            self.assertEqual(b.role, second)
            self.assertIs(self.h.acquire(first), a)
            self.check_call(handle, IDLE, a, b)
            self.t.ready(handle, True)
            self.check_call(handle, ACTIVE, a, b)
            self.h.restore_music()
            self.h.restore_music()
            self.h.drop(first)
            self.idle(a, b)
            expected.extend([("connect", "buds", index), ("release", "buds", index)])
            self.assertEqual(self.r.events, expected)
        self.no_faults()

    def test_join_drop_and_rejoin(self):
        for (first, second), early in product(ORDERS, [True, False]):
            with self.subTest(first=first, early=early):
                a = self.h.acquire(first)
                key = self.t.handle
                if early:
                    self.t.ready(key, True)
                b = self.h.acquire(second)
                self.check_call(key, ACTIVE if early else IDLE, a, b)
                self.h.drop(first)
                self.h.drop(first)
                self.assertEqual(a.state, "stopped")
                self.check_call(key, ACTIVE if early else IDLE, b)
                if not early:
                    self.t.ready(key, True)
                c = self.h.acquire(first)
                self.assertIsNot(c, a)
                self.check_call(key, ACTIVE, b, c)
                self.h.drop(second)
                self.check_call(key, ACTIVE, c)
                self.h.drop(first)
                self.idle(a, b, c)
                self.no_faults()

    def test_genuine_fault_latches_until_release(self):
        for lost, late in product([False, True], repeat=2):
            with self.subTest(lost=lost, late=late):
                a = self.h.acquire("speaker")
                key = self.t.handle
                if not late:
                    b = self.h.acquire("mic")
                if lost:
                    self.t.ready(key, True)
                    self.t.lost(key)
                else:
                    self.t.ready(key, False)
                if late:
                    self.check_call(key, ERROR, a)
                    b = self.h.acquire("mic")
                self.check_call(key, ERROR, a, b)
                self.h.drop("speaker")
                self.check_call(key, ERROR, b)
                self.h.restore_music()
                self.idle(a, b)
                new = self.h.acquire("mic")
                self.check_call(self.t.handle, IDLE, new)
                self.t.ready(self.t.handle, True)
                self.check_call(self.t.handle, ACTIVE, new)
                self.h.restore_music()
                self.idle(new)

    def test_cancel_and_queued_callbacks(self):
        for event, when in product(["success", "failure", "loss"], ["idle", "waiting", "running"]):
            with self.subTest(event=event, when=when):
                a = self.h.acquire("mic")
                old = self.t.handle
                if event == "loss":
                    self.t.ready(old, True)
                self.h.restore_music()
                self.idle(a)
                if when != "idle":
                    b = self.h.acquire("speaker")
                    key = self.t.handle
                    if when == "running":
                        self.t.ready(key, True)
                snapshot = (self.r.events.copy(), self.g.events.copy())
                if event == "loss":
                    self.t.lost(old)
                else:
                    self.t.ready(old, event == "success")
                self.assertEqual((self.r.events, self.g.events), snapshot)
                if when != "idle":
                    self.check_call(key, ACTIVE if when == "running" else IDLE, b)
                    if when == "waiting":
                        self.t.ready(key, True)
                        self.check_call(key, ACTIVE, b)
                    self.h.restore_music()
                    self.idle(b)
                self.idle(a)
                self.no_faults()

    def test_other_device_keeps_playing(self):
        g2 = Graph()
        other = Headset(self.r, "car", g2)
        speaker = other.acquire("speaker")
        car = other.transport.handle
        other.transport.ready(car, True)
        mic = self.h.acquire("mic")
        handle = self.t.handle
        self.h.drop("mic")
        self.t.ready(handle, False)
        self.assertEqual(mic.state, "stopped")
        self.assertEqual(self.r.handles, {car: "car"})
        self.assertEqual(speaker.state, "running")
        self.assertEqual(g2.profile, "hfp")
        self.assertEqual(g2.attached, {speaker})
        other.restore_music()
        self.assertEqual(g2.state, IDLE)
        self.assertEqual(speaker.state, "stopped")
        self.idle(mic)
        self.no_faults()


if __name__ == "__main__":
    unittest.main(verbosity=2)
