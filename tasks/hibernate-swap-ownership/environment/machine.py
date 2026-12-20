"""Offline adapter. All mutable machine state lives in a fixture directory."""

import json
from pathlib import Path


class Machine:
    def __init__(self, root, fail=None):
        self._root = Path(root)
        self._swaps = self._root / "swaps.json"
        self._fail = fail
        self.calls = []
        self.run = self._root / "run"  # private directory for the hook, empty at boot

    @property
    def target(self):
        return (self._root / "resume").read_text().strip()

    @property
    def image_present(self):
        return (self._root / "image").is_file()

    @property
    def fstab(self):
        return (self._root / "fstab").read_text()

    def installed(self, part):
        return (self._root / part).is_file()

    def _attempt(self, operation, name=None):
        self.calls.append(operation if name is None else f"{operation} {name}")
        if operation == self._fail:
            raise OSError(f"{operation} failed")

    def install(self, part):
        if part not in ("hook", "bypass"):
            raise ValueError(part)
        self._attempt(part)
        (self._root / part).touch()

    def write_fstab(self, text):
        self._attempt("fstab")
        (self._root / "fstab").write_text(text)

    def activation(self, name):
        """An integer unique to this activation, or None if inactive."""
        return json.loads(self._swaps.read_text())["active"].get(name)

    def swapon(self, name):
        """Activate an inactive swap and return its new activation number."""
        self._attempt("swapon", name)
        state = json.loads(self._swaps.read_text())
        if name in state["active"]:
            raise OSError("already active")
        state["serial"] += 1
        state["active"][name] = state["serial"]
        self._swaps.write_text(json.dumps(state))
        return state["serial"]

    def swapoff(self, name):
        self._attempt("swapoff", name)
        state = json.loads(self._swaps.read_text())
        if name not in state["active"]:
            raise OSError("already inactive")
        del state["active"][name]
        self._swaps.write_text(json.dumps(state))
