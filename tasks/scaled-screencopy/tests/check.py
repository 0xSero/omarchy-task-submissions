"""Observe renderer effects, without depending on Manager's data structures."""
import sys
import unittest
from collections import Counter

sys.path.insert(0, "/app")
from renderer import Output, Renderer, Request
from manager import Manager

PANEL = Output("eDP-1", 2, (1512, 982))
DOCK = Output("DP-2", 1.25, (1920, 1080))
CROP = (7, 5, 640, 480)


class Recording(unittest.TestCase):
    def setUp(self):
        self.gpu = Renderer()
        self.m = Manager(self.gpu)
        self.sequence = 0

    def take(self, client="wf", output=PANEL, region=CROP, cursor=True, *, hold=False):
        self.sequence += 1
        frame = f"buffer-{self.sequence}"
        req = Request(client, output, region, cursor)
        sid = self.m.capture(req, frame)
        self.assertEqual(self.gpu.live[sid], (client, output, req.pixels(), cursor))
        self.assertEqual(self.gpu.pending[frame], sid)
        self.assertIn(sid, self.gpu.copying)
        if not hold:
            self.m.done(frame)
            self.assertNotIn(frame, self.gpu.pending)
        return sid, frame

    def state(self, active, draining=()):
        self.assertEqual(self.gpu.copying, set(active))
        self.assertEqual(set(self.gpu.live), set(active).union(draining))

    def drained(self):
        self.state([])
        self.assertFalse(self.gpu.pending)
        counts = Counter(event[0] for event in self.gpu.events)
        self.assertEqual(counts, Counter(open=self.gpu.allocations, stop=self.gpu.allocations,
                                         free=self.gpu.allocations, submit=self.sequence,
                                         complete=self.sequence))

    def test_long_recordings(self):
        for output in (PANEL, DOCK, Output("HDMI-A-1", 1, (1280, 720))):
            for region in (CROP, (0, 0, *output.size), None):
                with self.subTest(output=output, region=region):
                    before = self.gpu.allocations
                    ids = {self.take(output=output, region=region)[0] for _ in range(240)}
                    self.assertEqual(len(ids), 1)
                    self.assertEqual(self.gpu.allocations, before + 1)
                    self.state(ids)
                    self.m.disconnect("wf")
                    self.drained()

    def test_physical_box_can_look_like_a_different_logical_box(self):
        a = (4, 6, 320, 200)
        b = (8, 12, 640, 400)
        x, _ = self.take(region=a)
        y, _ = self.take(region=b)
        self.assertNotEqual(x, y)
        self.assertEqual(self.take(region=a)[0], x)
        self.assertEqual(self.take(region=b)[0], y)
        self.m.disconnect("wf")
        self.drained()

    def test_fractional_ties_and_isolation(self):
        # At 0.75x, x=1 and x=2 are distinct but x=2 and x=3 coincide.
        small = Output("virtual", 0.75, (2560, 1440))
        a, b, c = [self.take(output=small, region=(x, 0, 32, 64))[0]
                   for x in (1, 2, 3)]
        self.assertNotEqual(a, b)
        self.assertEqual(b, c)
        self.m.mode_change(small.name)
        jobs = [("wf", DOCK, (2, 6, 642, 202), True),
                ("wf", DOCK, (2, 6, 642, 202), False),
                ("wf", DOCK, None, False),
                ("wf", DOCK, (0, 0, *DOCK.size), False),
                ("wf", PANEL, None, False),
                ("portal", DOCK, None, False)]
        ids = [self.take(*job)[0] for job in jobs]
        self.assertEqual(len(set(ids)), len(jobs))
        for job, sid in reversed(list(zip(jobs, ids))):
            self.assertEqual(self.take(*job)[0], sid)
        self.m.mode_change(DOCK.name)
        self.state([ids[4]])
        self.m.disconnect("wf")
        self.drained()

    def test_disconnect_with_inflight_frames_and_reused_client(self):
        old, first = self.take(hold=True)
        second_sid, second = self.take(hold=True)
        self.assertEqual(old, second_sid)
        self.take(output=DOCK)
        other, _ = self.take("other")
        self.m.disconnect("wf")
        self.m.disconnect("wf")
        self.state([other], [old])
        self.assertEqual(self.gpu.pending, {first: old, second: old})
        new, last = self.take(hold=True)
        self.assertNotEqual(new, old)
        self.m.done(second)
        self.state([other, new], [old])
        self.m.done(first)
        self.state([other, new])
        self.assertEqual(self.take("other")[0], other)
        self.m.done(last)
        self.m.disconnect("other")
        self.m.disconnect("wf")
        self.drained()

    def test_mode_change_then_disconnect_before_release(self):
        old, f = self.take(hold=True)
        self.take("portal")
        dock, _ = self.take(output=DOCK)
        self.m.mode_change(PANEL.name)
        self.m.mode_change(PANEL.name)
        self.state([dock], [old])
        new, g = self.take(hold=True)
        self.assertNotEqual(old, new)
        self.m.mode_change(PANEL.name)
        resized = Output(PANEL.name, 1.5, (1800, 1120))
        now, h = self.take(output=resized, hold=True)
        self.state([dock, now], [old, new])
        self.m.done(g)
        self.state([dock, now], [old])
        self.m.disconnect("wf")
        self.state([], [old, now])
        self.m.done(h)
        self.state([], [old])
        self.m.done(f)
        self.drained()
        self.assertEqual(self.gpu.allocations, 5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
