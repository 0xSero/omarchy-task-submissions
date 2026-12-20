import sys
from random import Random

sys.path.insert(0, '/app')
from bridge import Bridge
from guard import Guard


class Trace:
    def __init__(self):
        self.port = Bridge()
        self.guard = Guard(self.port)
        self.expected = []

    def check(self, *actions):
        self.expected.extend(actions)
        assert self.port.events == self.expected, (self.port.now, self.port.events, self.expected)

    def screens(self, at, *names):
        self.port.advance(at)
        snapshot = list(names)
        self.guard.screens(snapshot)
        assert snapshot == list(names)
        self.check()

    def wait(self, until, *actions):
        self.port.advance(until)
        self.check(*actions)

    def reply(self, at, code, *actions):
        self.wait(at)
        self.port.complete(code)
        self.check(*actions)

    def quiet(self, until):
        previous = list(self.port.wakes)
        self.wait(until)
        assert self.port.wakes == previous, ('idle wake', self.port.wakes, previous)


def healthy():
    t = Trace()
    t.screens(0)
    t.screens(3, None, '  ', '')
    t.screens(20, 'DP-1', 'DP-2')
    t.screens(70, 'DP-2')
    t.screens(120, 'HDMI-A-1', '')
    t.quiet(1000)
    assert not t.port.wakes
    t.screens(1010)
    t.screens(1011, None)
    t.quiet(2000)


def recovery(start, blank, rejected):
    t = Trace()
    t.screens(start - 5, 'eDP-1')
    t.screens(start - 4, *blank)
    t.screens(start, 'DP-3')
    t.screens(start + 2, 'DP-3', 'HDMI-A-2')
    t.screens(start + 7, 'HDMI-A-2')
    t.wait(start + 9.9)
    t.wait(start + 10, (start + 10, 'probe'))
    t.reply(start + 13, rejected)
    t.wait(start + 22.9)
    t.wait(start + 23, (start + 23, 'probe'))
    t.reply(start + 25, 1, (start + 25, 'recover'))
    t.screens(start + 33, 'DP-4')
    t.reply(start + 51, 2)
    t.wait(start + 61, (start + 61, 'probe'))
    t.reply(start + 62, 1, (start + 62, 'recover'))
    t.reply(start + 65, 0)
    assert t.port.wakes == [start + 10, start + 23, start + 61]
    t.quiet(start + 500)
    t.screens(start + 501)
    t.screens(start + 502, 'DP-1')
    t.wait(start + 520, (start + 512, 'probe'))


def flap():
    t = Trace()
    t.screens(0, 'DP-1')
    t.screens(7, '')
    t.screens(8, 'DP-1')
    t.screens(17, '  ')
    t.quiet(50)
    t.screens(60, 'DP-2')
    t.wait(70, (70, 'probe'))
    t.reply(71, 0)
    t.screens(77, None)
    t.screens(78, 'DP-3')
    t.wait(88, (88, 'probe'))
    assert t.port.wakes == [70, 88]
    t.screens(90)
    t.reply(94, 1)
    t.quiet(2000)


def in_flight(operation, reply_time, code):
    t = Trace()
    t.screens(0, 'DP-1')
    t.screens(1)
    t.screens(2, 'DP-2')
    t.wait(12, (12, 'probe'))
    if operation == 'recover':
        t.reply(13, 1, (13, 'recover'))
    t.screens(15)
    t.screens(17, 'DP-3')
    t.screens(20, '')
    t.screens(21, 'DP-4')
    due = max(31, reply_time)
    if reply_time >= 31:
        t.reply(reply_time, code, (due, 'probe'))
    else:
        t.reply(reply_time, code)
        t.wait(due, (due, 'probe'))
    t.reply(due + 2, 1, (due + 2, 'recover'))
    t.reply(due + 3, 0)
    t.quiet(due + 1000)


def shutdown(stage):
    t = Trace()
    t.screens(0, 'DP-1')
    t.screens(1)
    t.screens(2, 'DP-1')
    if stage != 'settling':
        t.wait(12, (12, 'probe'))
    if stage == 'recover':
        t.reply(14, 1, (14, 'recover'))
    t.guard.close()
    if stage != 'settling':
        t.reply(40, 1)
    t.quiet(1000)


healthy()
flap()
rng = Random(772)
for blank in ([], [None], [''], [' ', None, '']):
    for result in (0, 2, 124, None):
        recovery(rng.randrange(100, 5000), blank, result)
for reply_time in (22, 30, 31, 34, 83):
    for operation, code in [('probe', 1), ('probe', 124), ('recover', 0), ('recover', 3)]:
        in_flight(operation, reply_time, code)
for stage in ('settling', 'probe', 'recover'):
    shutdown(stage)

left, right = Trace(), Trace()
left.screens(0, 'DP-1')
right.screens(1, None)
left.screens(2)
right.screens(3, 'DP-1')
left.screens(4, 'DP-1')
right.guard.close()
left.wait(14, (14, 'probe'))
right.quiet(500)
