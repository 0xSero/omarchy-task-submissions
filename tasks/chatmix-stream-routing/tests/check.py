import json
import subprocess
import sys
from copy import deepcopy
from random import Random


def graph(**fields):
    return {
        'online': True, 'fallback': 'desk', 'wheel': 64, 'default': 'game',
        'sinks': ['game', 'chat', 'usb', 'desk', 'screen'],
        'trims': {'game': 37, 'chat': 84},
        'playbacks': {
            'game': {'index': 0, 'gain': 100, 'sink': 'usb'},
            'chat': {'index': 1, 'gain': 100, 'sink': 'usb'},
        },
        'rules': {}, 'apps': [],
    } | fields


def app(index, sink, key, role='music', binary='demo'):
    return {'index': index, 'sink': sink, 'properties': {
        'application.id': key, 'application.process.binary': binary,
        'application.name': 'Panel', 'media.role': role}}


def play(sink, game=100, chat=100, start=0):
    return {'game': {'index': start, 'gain': game, 'sink': sink},
            'chat': {'index': start + 1, 'gain': chat, 'sink': sink}}


def check(steps):
    samples, expected = zip(*steps)
    result = subprocess.run([sys.executable, '-B', '/app/mix.py'],
                            input=json.dumps(samples), text=True, capture_output=True, timeout=6)
    assert result.returncode == 0, result.stderr[:160]
    actual = json.loads(result.stdout)
    assert len(actual) == len(expected)
    for index, (got, wanted) in enumerate(zip(actual, expected)):
        assert sorted(got) == sorted(wanted), (index, got, wanted)


def gain(i, percent):
    return ['gain', i, percent]


def move(i, name):
    return ['move', i, name]


def controls():
    steps = []
    rng = Random(3831)
    for wheel in range(129):
        target = round(100 * (64 - abs(wheel - 64)) / 64)
        channel = 1 if wheel < 64 else 0
        frame = graph(wheel=wheel, trims={'game': rng.randrange(101), 'chat': rng.randrange(101)})
        steps.append((frame, [gain(channel, target)] if target != 100 else []))
        ready = deepcopy(frame)
        ready['playbacks'][('game', 'chat')[channel]]['gain'] = target
        ready['wheel'] = None
        steps.append((ready, []))
        replacement = graph(wheel=None, playbacks=play('usb', start=99))
        steps.append((replacement, [gain(99 + channel, target)] if target != 100 else []))
    check(steps)


def handoff():
    outputs = ['game', 'chat', 'desk', 'screen']
    native = outputs + ['usb-chat', 'usb-game', 'usb']
    both = play('desk')
    check([
        (graph(wheel=0), [gain(1, 0)]),
        (graph(online=False, wheel=124, playbacks=play('usb', chat=0)),
         [move(0, 'desk'), move(1, 'desk'), gain(1, 100)]),
        (graph(online=None, wheel=128, playbacks=both), []),
        (graph(sinks=outputs, playbacks=both), []),
        (graph(online=False, fallback=None, playbacks=both), []),
        (graph(online=False, fallback='unavailable', playbacks=both), []),
        (graph(online=None, playbacks=both), []),
        (graph(online=True, playbacks=both, wheel=None),
         [move(0, 'usb'), move(1, 'usb'), gain(1, 0)]),
        (graph(online=None, wheel=None), [gain(1, 0)]),
        (graph(sinks=native, wheel=112, playbacks=play('usb', 23, 71)),
         [move(0, 'usb-game'), move(1, 'usb-chat'), gain(0, 100), gain(1, 100)]),
        (graph(sinks=outputs + ['usb-chat', 'usb'], wheel=None), [gain(1, 0)]),
        (graph(online=False, wheel=64), [move(0, 'desk'), move(1, 'desk')]),
        (graph(online=None, fallback='screen', playbacks=both, wheel=64),
         [move(0, 'usb'), move(1, 'usb')]),
        (graph(online=None, fallback=None, sinks=outputs, playbacks=both), []),
    ])


def routing():
    call = app(5, 'game', 'app.meet', 'Communication')
    next_app = app(5, 'game', 'app.phone', 'PHONE')
    one = app(6, 'chat', 'app.music')
    fallback = app(7, 'usb', '', binary='editor')
    named = app(8, 'game', '', binary='')
    other = app(9, 'screen', 'app.meet', 'phone')
    loop = app(10, 'game', 'app.meet', 'phone', 'pw-loopback')
    check([
        (graph(apps=[call, one, loop, other]), [move(5, 'chat')]),
        (graph(apps=[call, one]), []),
        (graph(apps=[next_app, one]), [move(5, 'chat')]),
        (graph(apps=[next_app, one], rules={'app.music': 'game', 'app.phone': 'chat'}),
         [move(5, 'chat'), move(6, 'game')]),
        (graph(apps=[call, other, loop], rules={'app.meet': 'game'}), []),
        (graph(apps=[fallback, named], default='screen', rules={'editor': 'chat', 'Panel': 'chat'}),
         [move(7, 'chat'), move(8, 'chat')]),
        (graph(apps=[call]), [move(5, 'chat')]),
        (graph(apps=[call]), []),
        (graph(apps=[fallback], default='screen'), []),
        (graph(apps=[fallback, app(3, 'usb', 'voice', 'phone')]), [move(7, 'game'), move(3, 'chat')]),
        (graph(apps=[app(3, 'usb-chat', 'music')], sinks=['game', 'chat', 'usb-chat', 'usb']),
         [move(3, 'chat')]),
        (graph(apps=[app(4, 'desk', 'voice', 'phone')], online=False,
               playbacks=play('desk'), rules={'voice': 'chat'}), []),
    ])
    partial = play('usb')
    del partial['game']
    check([
        (graph(apps=[call], wheel=128), [move(5, 'chat'), gain(0, 0)]),
        (graph(playbacks=partial, wheel=0, apps=[fallback]), []),
        (graph(sinks=['game', 'usb'], wheel=0, apps=[fallback]), []),
        (graph(sinks=['game', 'chat'], wheel=0), []),
        (graph(apps=[call], wheel=None), [gain(0, 0)]),
    ])


controls()
handoff()
routing()
