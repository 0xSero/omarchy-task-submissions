"""Offline compositor. One input event per line, one scanout report per event."""

import json
import sys

from shell import Desktop


class Display:
    def __init__(self, port, changes):
        self.port = port
        self.changes = changes
        self.visible = "blank"
        self.can_release = True
        self._still = self._video = None

    def cover(self, pixels):
        self._still = bytes(pixels)
        self._sample()

    def release(self):
        if not self.can_release:
            return False
        self._still = None
        self._sample()
        return True

    def flip(self, pixels):
        self._video = None if pixels is None else bytes(pixels)
        self._sample()

    def _sample(self):
        if self._still is not None:
            image = "still:" + self._still.hex()
        elif self._video is not None:
            image = "video:" + self._video.hex()
        else:
            image = "blank"
        if image != self.visible:
            self.visible = image
            self.changes.append([self.port, image])


def main():
    desktop = Desktop()
    displays = {}
    changes = []
    scratch = bytearray(4)
    for line in sys.stdin:
        changes.clear()
        event, port, *args = json.loads(line)
        if event == "plug":
            connection, pixels = args
            displays[port] = Display(port, changes)
            desktop.plug(port, connection, displays[port], bytes.fromhex(pixels))
        elif event == "unplug":
            desktop.unplug(port)
            del displays[port]
        elif event == "still":
            desktop.still(port, bytes.fromhex(args[0]))
        elif event == "play":
            desktop.play(port, args[0])
        elif event == "gate":
            displays[port].can_release = args[0]
            if args[0]:
                desktop.writable(port)
        else:
            if event == "decoded":
                scratch[:] = bytes.fromhex(args[-1])
                args[-1] = scratch
            desktop.notify(port, event, *args)
        visible = {name: d.visible for name, d in displays.items()}
        print(json.dumps({"visible": visible, "changes": changes}), flush=True)


if __name__ == "__main__":
    main()
