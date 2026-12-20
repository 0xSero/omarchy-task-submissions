#!/bin/bash
set -eu
cat > /app/evidence.py <<'PY'
def mode(text):
    for line in text.splitlines():
        fields = line.split(None, 1)
        if len(fields) == 2 and fields[0] == 'type':
            return fields[1].strip()
    return None


def suspects(radio, status, devices):
    if radio not in ('enabled', 'timeout'):
        return {}
    timed_out = radio == 'timeout' or status is None
    states = {}
    if not timed_out:
        for row in status.splitlines():
            if not row.strip():
                continue
            name, kind, state = row.split(':', 2)
            if kind == 'wifi':
                states[name] = state

    protected = set()
    candidates = {}
    for name, dev in sorted(devices.items()):
        silent = dev.info is None
        if dev.blocked or (not silent and (
                mode(dev.info) != 'managed' or (dev.link or '').strip().startswith('Connected '))):
            protected.add(dev.phy)
            continue
        if timed_out:
            stuck = silent
        else:
            state = states.get(name)
            stuck = (state is None or state == 'connected' or state.startswith('connected ')
                     or (state == 'unavailable' and silent))
        if stuck:
            candidates.setdefault(dev.phy, name)
    return {phy: name for phy, name in candidates.items() if phy not in protected}
PY

cat > /app/watcher.py <<'PY'
from dataclasses import dataclass

from evidence import suspects


@dataclass
class Episode:
    attempts: int = 0
    next_try: int = 0
    announced: bool = False
    stopped: bool = False


class Watcher:
    def __init__(self, reload, notify):
        self.reload = reload
        self.notify = notify
        self.episodes = {}

    def poll(self, now, radio, status, devices):
        targets = suspects(radio, status, devices)
        previous = self.episodes
        self.episodes = {}
        for phy, name in sorted(targets.items()):
            if phy not in previous:
                self.episodes[phy] = Episode()
                continue
            state = self.episodes[phy] = previous[phy]
            if state.stopped:
                continue
            if state.attempts == 3:
                self.fail(phy, state)
            elif now >= state.next_try:
                state.attempts += 1
                state.next_try = now + 120
                code = self.reload(name)
                if code == 69:
                    self.fail(phy, state)
                elif code == 0 and not state.announced:
                    state.announced = True
                    self.notify(phy, 'reloaded')

    def fail(self, phy, state):
        state.stopped = True
        self.notify(phy, 'failed')
PY
