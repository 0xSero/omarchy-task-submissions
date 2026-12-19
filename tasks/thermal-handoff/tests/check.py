"""Exact actuator traces, including side effects, with a fresh module per tick."""
from pathlib import Path
import random
import runpy
import tempfile

P, B, S = "performance", "balanced", "power-saver"
EPP = {P: "performance", B: "balance_power", S: "power"}


def values(name):
    return dict(profile=name, epp=EPP[name], cap=60 if name == S else 100)


class Device:
    def __init__(self, actual, fail):
        self.actual = actual
        self.fail = fail
        self.calls = []

    def read(self):
        return self.actual.copy()

    def write(self, key, value):
        self.calls.append((key, value))
        if key == self.fail:
            return False
        self.actual[key] = value
        if key == "profile":
            self.actual["epp"] = EPP[B]
        return True

    def refresh(self):
        self.calls.append("refresh")


class Session:
    def __init__(self, root, initial):
        self.root = root
        self.live = values(initial)
        self.dirty = False
        self.boot = None

    def step(self, now, source, temp, expected, request=None, fail=None, boot="A"):
        event = dict(boot=boot, now=now, source=source, temp=temp, request=request)
        if self.boot != boot:
            self.boot, self.dirty = boot, False
        before = self.live.copy()
        target = values(expected)
        # Derive the minimal trace from differences and the daemon's EPP reset.
        changes = []
        if before["profile"] != expected:
            changes.append(("profile", expected))
            before["epp"] = EPP[B]
        if before["epp"] != target["epp"]:
            changes.append(("epp", target["epp"]))
        if self.live["cap"] != target["cap"]:
            idx = 0 if self.live["cap"] > target["cap"] else len(changes)
            changes.insert(idx, ("cap", target["cap"]))
        trace = []
        final = self.live.copy()
        result = expected
        for k, v in changes:
            trace.append((k, v))
            if fail == k:
                result = None
                break
            self.dirty = True
            final[k] = v
            if k == "profile":
                final["epp"] = EPP[B]
        else:
            if self.dirty:
                trace.append("refresh")
                self.dirty = False
        device = Device(self.live, fail)
        tick = runpy.run_path("/app/repair.py")["tick"]
        arg = event.copy()
        got = tick(self.root, arg, device)
        assert arg == event, "changed event"
        assert (got, device.calls, self.live) == (result, trace, final), (
            event, fail, "expected", result, trace, final, "got", got, device.calls, self.live
        )


with tempfile.TemporaryDirectory() as root:
    s = Session(Path(root), B)
    s.step(0, None, None, B, P)
    s.step(1, "ac", 81, P)
    s.step(2, "battery", 80, B)
    s.step(3, "ac", 82, S, B, fail="profile")
    s.step(4, None, 50, S, P)
    s.step(115, "battery", 90, S, P)
    s.step(123, "ac", 70, S)
    s.step(234, "battery", 81, S)
    s.step(235, None, None, S)
    s.step(236, None, 81, P, B)
    s.step(237, "ac", 70, B)
    s.step(238, "ac", 90, S)
    s.step(0, None, None, B, boot="B")
    s.step(1, "battery", None, P, boot="B")
    s.step(2, "ac", 50, B, boot="B")

for seed in range(12):
    rng = random.Random(seed)
    with tempfile.TemporaryDirectory() as root:
        s = Session(Path(root), P)
        t = rng.randrange(10000)
        s.live["epp"] = EPP[S]  # right until profile changes
        s.step(t, "ac", 82, S, fail=["cap", "profile", "epp"][seed % 3])
        s.step(t+1, None, 80, S)
        s.step(t+120, "ac", 81, P, fail="cap")
        # Hardware completes the failed change externally. Refresh is still due.
        s.live["cap"] = 100
        s.step(t+121, None, 50, P)
        s.step(t+122, None, 50, P)
        s.live["cap"] = rng.randrange(61, 100)
        s.step(t+123, "battery", 60, B)
        s.step(t+124, "ac", 65, S, S, fail="epp")
        s.step(t+125, "ac", 65, S)
        s.step(t+126, "battery", 65, P, P, fail="profile")
        s.step(t+127, "ac", 65, S)
        s.step(t+128, "battery", 65, P)
        s.step(t+129, "battery", 83, S, fail="profile")
        s.live = values(B)
        s.step(0, None, 60, B, boot="next")

# Fault at every actuator boundary in every profile transition. Repeat with
# missing UPower data so retry depends on saved intent, not a repeated request.
for start in (S, B, P):
    for goal in (S, B, P):
        for failure in ("cap", "profile", "epp"):
            with tempfile.TemporaryDirectory() as root:
                s = Session(Path(root), start)
                s.step(0, "battery", 40, goal, goal, fail=failure)
                s.step(1, None, 40, goal, S if goal != S else P)
                s.step(2, "ac", 40, P)
                s.step(3, "battery", 40, goal)

# Only the EPP changes underneath us, followed by a failed transition
# that is superseded before the next tick. Do not finish the stale plan.
for profile in (P, B, S):
    with tempfile.TemporaryDirectory() as root:
        s = Session(Path(root), profile)
        s.live["epp"] = EPP[B if profile != B else P]
        s.step(0, "ac", 55, profile, profile, fail="epp")
        s.step(1, None, None, profile)
        s.step(2, "ac", 55, P, P)
        s.step(3, "ac", 55, S, S, fail="profile")
        s.step(4, "battery", 55, B)
        s.step(5, "ac", 55, S)
