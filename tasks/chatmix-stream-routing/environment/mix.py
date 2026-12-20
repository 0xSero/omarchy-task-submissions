import json
import sys

from router import assignments


class Mixer:
    def __init__(self):
        self.seen = set()

    def apply(self, frame):
        target = frame['fallback'] if frame['online'] is False else 'usb'
        wheel = frame['wheel'] or 64
        actions, self.seen = assignments(frame, self.seen)
        for name, player in frame['playbacks'].items():
            level = wheel if name == 'chat' else 128 - wheel
            gain = round(frame['trims'][name] * min(1, level / 64))
            actions.append(['gain', player['index'], gain])
            if player['sink'] != target:
                actions.append(['move', player['index'], target])
        return actions


if __name__ == '__main__':
    mixer = Mixer()
    json.dump([mixer.apply(frame) for frame in json.load(sys.stdin)], sys.stdout)
