#!/bin/bash
set -eu
cat > /app/mix.py <<'TASK_FILE'
import json
import sys

from router import assignments


CHANNELS = ('game', 'chat')


class Mixer:
    def __init__(self):
        self.seen = set()
        self.last_fallback = None
        self.wheel = 64

    def destinations(self, frame):
        sinks = set(frame['sinks'])
        if not set(CHANNELS) <= sinks or not all(key in frame['playbacks'] for key in CHANNELS):
            return None
        ready = None
        if {'usb-game', 'usb-chat'} <= sinks:
            ready = ('usb-game', 'usb-chat')
        elif 'usb' in sinks:
            ready = ('usb', 'usb')
        fallback = frame['fallback']
        if frame['online'] is False:
            return (fallback, fallback) if fallback in sinks else None
        if frame['online'] is None or not ready:
            if self.last_fallback == fallback and fallback in sinks:
                return (fallback, fallback)
        return ready

    def apply(self, frame):
        targets = self.destinations(frame)
        if not targets:
            return []
        self.last_fallback = frame['fallback'] if targets[0] == frame['fallback'] else None
        gains = (100, 100)
        if targets[0] == 'usb':
            if frame['wheel'] is not None:
                self.wheel = frame['wheel']
            gains = tuple(round(100 * min(64, part) / 64) for part in (128 - self.wheel, self.wheel))
        actions, self.seen = assignments(frame, self.seen)
        for name, target, gain in zip(CHANNELS, targets, gains):
            player = frame['playbacks'][name]
            if player['sink'] != target:
                actions.append(['move', player['index'], target])
            if player['gain'] != gain:
                actions.append(['gain', player['index'], gain])
        return actions


if __name__ == '__main__':
    mixer = Mixer()
    json.dump([mixer.apply(frame) for frame in json.load(sys.stdin)], sys.stdout)
TASK_FILE

cat > /app/router.py <<'TASK_FILE'
def app_key(props):
    for key in ('application.id', 'application.process.binary', 'application.name'):
        value = props.get(key)
        if isinstance(value, str) and value:
            return value
    return ''


def assignments(frame, previous):
    virtual = {'game', 'chat'}
    allowed = virtual | ({'usb', 'usb-game', 'usb-chat'} & set(frame['sinks']))
    actions, seen = [], set()
    for stream in frame['apps']:
        props = stream['properties']
        current = stream['sink']
        if current not in allowed or props.get('application.process.binary') == 'pw-loopback':
            continue
        key = app_key(props)
        identity = stream['index'], key
        seen.add(identity)
        choice = frame['rules'].get(key)
        if choice is None:
            if current not in virtual and frame['default'] not in virtual:
                continue
            if current == 'chat' or (current == 'game' and identity in previous):
                continue
            role = props.get('media.role', '').lower()
            call = role in ('communication', 'phone') or current == 'usb-chat'
            choice = 'chat' if call else 'game'
        if choice != current:
            actions.append(['move', stream['index'], choice])
    return actions, seen
TASK_FILE
