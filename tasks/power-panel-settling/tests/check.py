import sys
from copy import deepcopy
from random import Random

sys.path.insert(0, '/app')
from clock import Clock
from panel import Panel
from supply import Supply


class Meter(Clock):
    def __init__(self, start):
        super().__init__(start)
        self.wakes = []

    def call_at(self, when, callback):
        def measured():
            self.wakes.append(self.now)
            assert len(self.wakes) <= 12, 'idle polling'
            callback()
        return super().call_at(when, measured)


def sample(state='discharging', **changes):
    return dict(state=state, percent=76, watts=0.1, limit='on',
                to_empty=4530, to_full=8400) | changes


EMPTY = ('none', '', None)
DRAIN = ('discharging', 'battery', 4530)
CHARGE = ('charging', 'bolt', 8400)
HOLD = ('threshold', 'battery', None)
FULL = ('full', 'full', None)


class Desktop:
    def __init__(self, clock, on_battery, pack):
        self.clock = clock
        self.writes = []
        self.expected_writes = []
        self.inputs = []
        self.panels = []
        self.bus = Supply(clock, on_battery, self.keep(pack), self.save)

    def keep(self, pack):
        self.inputs.append((pack, deepcopy(pack)))
        return pack

    def save(self, slot, profile):
        self.writes.append((slot, profile))

    def attach(self, expected):
        frames = []
        panel = Panel(self.bus, lambda frame: frames.append((self.clock.now, frame)))
        self.panels.append((panel, frames, []))
        self.check(expected)
        return panel

    def detach(self, panel):
        panel.close()
        for i, (p, frames, history) in enumerate(self.panels):
            if p is panel:
                self.panels[i] = (None, frames, history)
                return
        raise AssertionError('unknown display')

    def check(self, expected, at=None):
        for panel, seen, history in self.panels:
            if panel is not None:
                if not history or history[-1][1] != expected:
                    history.append((self.clock.now if at is None else at, expected))
                assert seen == history, (self.clock.now, seen, history)
                assert panel.read() == expected, (self.clock.now, expected)
            assert seen == history, 'side effect from a read or a detached display'
        assert self.writes == self.expected_writes, self.writes
        assert all(pack == copy for pack, copy in self.inputs), 'mutated a UPower sample'

    def send(self, on_battery, pack, expected):
        self.bus.update(on_battery, self.keep(pack))
        self.check(expected)

    def pick(self, panel, slot, name):
        panel.choose(name)
        self.expected_writes.append((slot, name))
        assert self.writes == self.expected_writes


def weak_source(t, rebuild, churn):
    clock = Meter(t - 5)
    desk = Desktop(clock, True, sample('charging'))
    old = desk.attach(DRAIN)
    clock.advance(t)
    desk.send(False, sample(), CHARGE)
    clock.advance(t + rebuild)
    desk.detach(old)
    clock.advance(t + rebuild + 1)
    left = desk.attach(CHARGE)
    right = desk.attach(CHARGE)
    desk.send(False, sample(), CHARGE)
    clock.advance(t + 29.99)
    desk.check(CHARGE)
    clock.advance(t + 31)
    desk.check(DRAIN, t + 30)
    desk.pick(left, 'ac', 'performance')
    for n in range(churn):
        clock.advance(t + 32 + n)
        desk.send(False, sample('charging'), CHARGE)
        desk.send(False, sample(), DRAIN)
    clock.advance(t + 84)
    desk.send(False, sample('charging'), CHARGE)
    desk.detach(left)
    clock.advance(t + 89.99)
    desk.check(CHARGE)
    desk.attach(CHARGE)
    clock.advance(t + 400)
    desk.check(HOLD, t + 90)
    assert clock.wakes == [t + 30, t + 90], clock.wakes
    desk.send(False, sample('charging', limit='once'), CHARGE)
    desk.send(False, sample('charging', limit='off'), CHARGE)
    desk.send(False, sample('charging', watts=2, to_full=28800), HOLD)
    desk.send(False, sample('charging', watts=0.21), CHARGE)
    desk.send(False, sample('charging', watts=0.2), HOLD)
    desk.send(True, sample('charging'), DRAIN)
    desk.pick(right, 'battery', 'balanced')
    desk.check(DRAIN)


def bounce(t, delay):
    clock = Meter(t)
    desk = Desktop(clock, False, sample())
    panel = desk.attach(DRAIN)
    desk.send(True, sample('full', percent=100), DRAIN)
    desk.send(False, sample('pending'), HOLD)
    clock.advance(t + delay)
    desk.send(True, sample('pending'), DRAIN)
    desk.send(True, None, EMPTY)
    desk.pick(panel, 'battery', 'power-saver')
    t += delay + 3
    clock.advance(t)
    desk.send(False, None, EMPTY)
    desk.pick(panel, 'ac', 'balanced')
    clock.advance(t + 21)
    desk.send(False, sample('full', percent=100), FULL)
    desk.send(False, sample('full', percent=82), HOLD)
    desk.send(False, sample(), CHARGE)
    clock.advance(t + 30)
    desk.check(DRAIN)
    desk.send(False, sample('charging'), CHARGE)
    clock.advance(t + 90)
    desk.check(HOLD)
    desk.send(False, sample('charging', percent=99), CHARGE)
    clock.advance(t + 2000)
    desk.check(CHARGE)
    allowed = {t + 30, t + 90}
    if delay >= 30:
        allowed.add(t - delay - 3 + 30)
    assert set(clock.wakes) <= allowed and len(set(clock.wakes)) == len(clock.wakes), clock.wakes


def headless(t):
    clock = Meter(t)
    a = Desktop(clock, True, None)
    b = Desktop(clock, False, sample('charging'))
    b.attach(HOLD)
    a.send(False, sample(), CHARGE)
    clock.advance(t + 25)
    b.send(True, sample(), DRAIN)
    b.send(False, sample(), CHARGE)
    clock.advance(t + 40)
    first = a.attach(DRAIN)
    b.check(CHARGE)
    a.detach(first)
    a.send(False, sample('charging'), CHARGE)
    clock.advance(t + 100)
    a.attach(HOLD)
    b.check(DRAIN, t + 55)
    b.send(False, sample('charging'), CHARGE)
    clock.advance(t + 120)
    b.check(HOLD, t + 115)
    a.check(HOLD)
    assert set(clock.wakes) <= {t + 30, t + 55, t + 90, t + 115}
    assert len(clock.wakes) == len(set(clock.wakes))


rng = Random(8401)
for delay in (1, 12, 26, 29, 30, 31, 57, 86):
    start = rng.randrange(10, 100000)
    weak_source(start, rng.randrange(1, 28), rng.randrange(1, 9))
    bounce(start, delay)
    headless(start)
