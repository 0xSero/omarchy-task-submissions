"""A small, synchronous model of Hyprland dispatch on reconnect."""

from copy import deepcopy


class Busy(Exception):
    """A dispatch was rejected before the desktop changed."""


class Desk:
    def __init__(self, first, slots, focus, grouping=True, reject=None):
        self.first = first
        self._slots = deepcopy(slots)
        self._focus = focus
        self._grouping = grouping
        self._reject = reject

    def slots(self):
        """Snapshot {id: (kind, [group, ...])}. Groups are address tuples."""
        return deepcopy(self._slots)

    def focus(self):
        """The unrelated panel window and the slot shown on the new output."""
        return self._focus

    def show(self, focus):
        """Restore a previously observed focus pair."""
        self._focus = focus

    def grouping(self):
        return self._grouping

    def set_grouping(self, enabled):
        self._grouping = enabled

    def vacate(self, target):
        """Switch away from an empty temporary workspace to release its ID."""
        if self._slots[target] != ("temporary", []):
            raise ValueError("cannot vacate this workspace")
        del self._slots[target]

    def _dispatch(self):
        if self._reject is not None:
            if self._reject == 0:
                self._reject = None
                raise Busy()
            self._reject -= 1

    def rename(self, source, target):
        """Move a whole workspace. Even an empty workspace owns its ID."""
        if target in self._slots:
            raise ValueError("ID taken")
        self._dispatch()
        self._slots[target] = self._slots.pop(source)
        self._focus = (self._slots[target][1][0][0], target)

    def send(self, address, target):
        """A move carries the entire group. Closing the last group frees the source."""
        dest = self._slots[target][1]
        for slot, (_, groups) in self._slots.items():
            for group in groups:
                if address in group:
                    if slot == target:
                        raise ValueError("address already moved")
                    self._dispatch()
                    groups.remove(group)
                    if not groups:
                        del self._slots[slot]
                    if self._grouping and dest:
                        dest[-1] += group
                    else:
                        dest.append(group)
                    self._focus = (address, target)
                    return
        raise ValueError("unknown address")


if __name__ == "__main__":
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from compositor import Desk as Monitor
    from restore import restore

    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "merged.json"
        path.write_text('{"2":[11,null],"3":[12,null]}')
        states = {i: ("persistent", []) for i in range(11, 15)}
        states[1] = ("temporary", [("mail",)])
        states[2] = ("temporary", [("editor", "docs"), ("terminal",)])
        states[3] = ("temporary", [("chat",)])
        desk = Monitor(11, states, ("mail", 11))
        print("Before", desk.slots())
        print("Result", restore(desk, path))
        print("After", desk.slots(), "focus", desk.focus(), "remaining", path.read_text())
