"""Synthetic logind installation and observable service boundary; no host I/O."""
from dataclasses import dataclass


def seed(root):
    files = {
        "etc/systemd/logind.conf": "[Login]\nHandleLidSwitch=suspend\n",
        "usr/lib/systemd/logind.conf.d/10-platform.conf": (
            "[Login]\nHandleLidSwitchDocked=ignore\n"
        ),
        "etc/systemd/logind.conf.d/80-site.conf": "[Login]\nIdleAction=ignore\n",
    }
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


@dataclass(frozen=True)
class Sample:
    time: int
    closed: bool
    ac: bool
    ports: tuple = ()
    wake: bool = False
    stay_awake: bool = False


class Manager:
    """Service double. The harness supplies independent before/after observations."""

    def __init__(self, before, after, accepted=True):
        self._live = before
        self._after = after
        self._accepted = accepted
        self.calls = []
        self.reasons = set()

    def read(self):
        """Return an action dict (possibly incomplete), or None if unavailable."""
        self.calls.append("read")
        return None if self._live is None else self._live.copy()

    def reload(self):
        """Return whether the reload request was accepted."""
        self.calls.append("reload")
        if self._accepted:
            self._live = self._after
        return self._accepted

    def restart(self):
        self.calls.append("restart")
        self._live = self._after

    def request_reboot(self, reason):
        self.calls.append("request_reboot")
        self.reasons.add(reason)
