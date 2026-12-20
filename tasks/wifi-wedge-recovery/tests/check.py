import sys
from random import Random

sys.path.insert(0, '/app')
from snapshot import Device
from watcher import Watcher


def card(phy, mode='managed', link='Not connected.', blocked=False):
    info = None if mode is None else f'Interface test\n\twiphy 2\n\ttype   {mode}  \n\tchannel 1'
    return Device(phy, info, link, blocked)


class Trace:
    def __init__(self):
        self.actions = []
        self.service = Watcher(self.reload, self.notify)

    def reload(self, name):
        self.actions.append(('reload', name))
        return self.codes.get(name, 0)

    def notify(self, phy, event):
        self.actions.append((phy, event))

    def poll(self, at, devices, status, *expected, radio='enabled', codes=None):
        self.codes = codes or {}
        before = devices.copy()
        self.actions.clear()
        self.service.poll(at, radio, status, devices)
        assert before == devices, 'the next poll shares this snapshot'
        assert self.actions == list(expected), (at, radio, status, expected, self.actions)


def classify():
    unknown = card('board', None, 'Connected to stale')
    station = card('board')
    online = card('board', link='  Connected to lab\n')
    # Every row runs twice; this also exercises an early boot before 120 seconds.
    rows = [
        ('enabled', 'connected', station, True),
        ('enabled', 'connected (externally)', station, True),
        ('enabled', 'connected', card('board', link=None), True),
        ('enabled', 'connected', online, False),
        ('enabled', 'unavailable', station, False),
        ('enabled', 'unavailable', unknown, True),
        ('enabled', 'unmanaged', unknown, False),
        ('enabled', 'disconnected', station, False),
        ('enabled', 'connecting', station, False),
        ('enabled', 'missing', station, True),
        ('enabled', 'missing', online, False),
        ('enabled', 'missing', unknown, True),
        ('timeout', 'connected', station, False),
        ('timeout', 'unmanaged', unknown, True),
        ('enabled', None, station, False),
        ('enabled', None, unknown, True),
        ('disabled', None, unknown, False),
        ('error', 'connected', unknown, False),
        ('disabled', 'connected', station, False),
        ('enabled', 'connected', card('board', blocked=True), False),
    ]
    for radio, state, device, suspect in rows:
        status = 'cable:ethernet:connected\nold:wifi:unavailable\n'
        if state is None:
            status = None
        elif state == 'missing':
            status += 'nic:ethernet:disconnected'
        else:
            status += f'nic:wifi:{state}'
        t = Trace()
        t.poll(0, {'nic': device}, status, radio=radio)
        expected = [('reload', 'nic'), ('board', 'reloaded')] if suspect else []
        t.poll(1, {'nic': device}, status, *expected, radio=radio)


def siblings():
    for protected in [card('p', kind) for kind in ('AP', 'mesh point', 'IBSS', 'monitor')] + [
        card('p', link='Connected to demo'), card('p', None, blocked=True)
    ]:
        for status in (None, 'aux:wifi:connected\nmain:wifi:connected\nusb:wifi:unavailable'):
            devices = {'main': card('p', None), 'aux': protected, 'usb': card('q', None)}
            t = Trace()
            t.poll(500, devices, status)
            t.poll(515, devices, status, ('reload', 'usb'), ('q', 'reloaded'))
            t.poll(516, {'main': devices['main']}, status)
            t.poll(517, {'main': devices['main']}, status, ('reload', 'main'), ('p', 'reloaded'))


def identities():
    t = Trace()
    a, b = card('a'), card('b')
    status = 'same:wifi:connected\n'
    t.poll(300, {'same': a}, status)
    t.poll(315, {'same': b}, status)
    t.poll(330, {'same': a}, status)
    t.poll(345, {'zzz': a, 'bbb': a, 'aaa': b}, 'zzz:wifi:connected',
           ('reload', 'bbb'), ('a', 'reloaded'))
    t.poll(355, {'new': a, 'aaa': b}, '', ('reload', 'aaa'), ('b', 'reloaded'))
    t.poll(356, {'new': a, 'aaa': b}, 'new:wifi:disconnected')
    t.poll(365, {'new': a, 'aaa': b}, '')
    t.poll(375, {'new': a, 'aaa': b}, '', ('reload', 'new'), ('a', 'reloaded'))
    t.poll(475, {'new': a, 'aaa': b}, '', ('reload', 'aaa'))
    t.poll(495, {'renamed': a}, '', ('reload', 'renamed'))
    t.poll(496, {}, '')
    t.poll(497, {'new': a}, '')
    t.poll(498, {'new': a}, '', ('reload', 'new'), ('a', 'reloaded'))


def refusal():
    t = Trace()
    devices = {'a': card('y'), 'z': card('x')}
    t.poll(0, devices, '')
    t.poll(2, devices, '', ('reload', 'z'), ('x', 'failed'),
           ('reload', 'a'), ('y', 'reloaded'), codes={'z': 69})
    t.poll(122, devices, '', ('reload', 'a'))
    t.poll(500, devices, '', ('reload', 'a'))
    t.poll(501, devices, '', ('y', 'failed'))
    t.poll(900, devices, '')
    t.poll(901, devices, '', radio='disabled')
    t.poll(902, devices, '')
    t.poll(903, devices, '', ('reload', 'z'), ('x', 'reloaded'),
           ('reload', 'a'), ('y', 'reloaded'))


def budget(start, outcomes, recover):
    t = Trace()
    devs = {'main': card('r')}
    t.poll(start, devs, '')
    start += 3
    announced = False
    for n, code in enumerate(outcomes):
        now = start + 120 * n
        if n:
            t.poll(now - 1, devs, '')
        events = [('reload', 'main')]
        if not code and not announced:
            events.append(('r', 'reloaded'))
            announced = True
        t.poll(now, devs, '', *events, codes={'main': code})
    if recover:
        t.poll(now + 1, devs, 'main:wifi:disconnected')
    else:
        t.poll(now + 1, devs, '', ('r', 'failed'))
        t.poll(now + 500, devs, '')
    t.poll(now + 501, devs, None)
    t.poll(now + 502, devs, '')
    t.poll(now + 503, devs, '', ('reload', 'main'), ('r', 'reloaded'))


classify()
siblings()
identities()
refusal()
rng = Random(9102)
for sequence in [(0, 0, 0), (1, 2, 124), (124, 0, 1), (1, 2, 0)]:
    for recovered in (False, True):
        budget(rng.randrange(4500), sequence, recovered)
