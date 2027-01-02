"""Verify the two halves independently, then replay the actual Bash conversation."""
import copy
import itertools
import random
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from replay import Wire, query


def expect(got, want, case):
    if got != want:
        raise AssertionError(f"{case}: expected {want!r}, got {got!r}")


def slots():
    # Two slots, one prior frame. A withdrawn sender can leave a visible card.
    checked = 0
    for frame, pending, refs in itertools.product(
        ({}, {"A": 7}, {"A": 3, "B": 5}),
        ({}, {"A": 7}, {"A": 11}, {"B": 7}, {"A": 3, "B": 5}),
        (set(), {"A"}, {"B"}, {"A", "B"}),
    ):
        if not refs.issubset(pending):
            continue
        state = dict(reserved=pending, visible=frame, attached=refs)
        original = copy.deepcopy(state)
        retained = {pending[key] for key in refs}
        for ticket in (3, 5, 7, 11, 111):
            expect(query("hasId", ticket, state), "yes" if ticket in retained else "no",
                   (original, ticket))
            checked += 1
        expect(query("count", 0, state), str(len(frame)), "visible count")
        expect(query("location", 7, state), "unknown", "other requests")
        expect(state, original, "read-only probe")
    print(checked, "ownership queries passed", flush=True)


def reproduce():
    # Same 100-card demonstration as the image. Inspect the deck, not just the calls.
    with Wire() as wire:
        for i in range(100):
            wire.send("quiet", "crash", "seed", str(i))
        def crash(t, pid):
            return wire.event(t, t, "crash", "renderer", pid)
        def sent(pid, ticket):
            return [["send", "print", "crash", "renderer", pid],
                    ["ipc", "notifications", "hasId", ticket]]
        expect(crash(101, "801"), sent("801", "200"), "full deck")
        expect(len(wire.reserved), 100, "capacity")
        for slots in (wire.reserved, wire.visible):
            slots.pop("card-100")
        wire.attached.remove("card-100")
        expect(crash(104, "802"), sent("802", "201"), "space available")
        expect(crash(130, "803"), [], "second alert accepted")
        expect({n for n in wire.visible.values() if n >= 200}, {201}, "new cards")
    print("100-card replay passed", flush=True)


class Scene(Wire):
    # One send, then (if possible) one synchronous check. No wall clock.
    def send(self, mode, kind, app, detail):
        case = self.outcome
        if case == "empty":
            return 0, ""
        if case == "bad":
            return 0, self.bad
        if case == "bus error":
            return 1, str(self.next_id)
        n = self.next_id
        self.next_id += 1
        self.reserved = {"other": n - 500}
        self.visible = self.reserved.copy()
        self.attached = {"other"}
        if case == "full":
            for i in range(99):
                key = f"seed{i}"
                self.reserved[key] = i + 1
                self.attached.add(key)
                if i < 80:
                    self.visible[key] = i + 1
        else:
            self.reserved["row"] = n
            self.attached.add("row")
            if case != "queued":
                self.visible["row"] = n
            if case == "withdrawn":
                self.attached.remove("row")
            if case == "superseded":
                self.reserved["row"] = n + 1
            if case == "rebound":
                self.visible["row"] = n - 1
        return 0, str(n) if mode == "print" else ""

    def ipc(self, method, number):
        if self.outcome == "ipc error":
            return 1, "yes"
        if self.outcome == "unknown":
            return 0, "unknown"
        return super().ipc(method, number)


def replay(events):
    # Specification by history: only a retained alert leaves a 60-second interval.
    intervals = []
    kill_stamp = None
    with Scene() as wire:
        wire.next_id = 84821
        for index, (now, stamp, kind, app, detail, case) in enumerate(events):
            key = (kind, app, detail if kind == "oom" else None)
            if kind == "oom":
                kill_stamp = stamp
            secondary = kind == "crash" and kill_stamp is not None and -1 <= stamp - kill_stamp <= 15
            blocked = secondary or any(k == key and now < until for k, until in intervals)
            wire.outcome = case
            wire.bad = case[4:] if case.startswith("bad:") else ""
            if wire.bad:
                wire.outcome = "bad"
            if case == "largest":
                wire.next_id = 4294967295
            ticket = wire.next_id
            want = []
            if not blocked:
                want.append(["send", "print", kind, app, detail])
                if wire.outcome not in ("empty", "bus error", "bad"):
                    want.append(["ipc", "notifications", "hasId", str(ticket)])
                if case in ("visible", "queued", "rebound", "largest"):
                    intervals.append((key, now + 60))
            actual = wire.event(now, stamp, kind, app, detail)
            expect(actual, want, f"event {index} {events[index]}")
    print(len(events), "events passed", flush=True)


def series():
    # First alert gets a number despite a full deck. Room appears before the next.
    return [
        (100, 90, "crash", "ink", "801", "full"),
        (103, 91, "crash", "ink", "802", "queued"),
        (104, 91, "crash", "other", "803", "visible"),
        (162, 161, "crash", "ink", "804", "visible"),
        (163, 162, "crash", "ink", "805", "withdrawn"),
        (164, 163, "crash", "ink", "806", "rebound"),
        (165, 164, "crash", "ink", "807", "visible"),
        (170, 162, "oom", "ink", "closed", "full"),
        (171, 161, "crash", "paint", "71", "visible"),
        (172, 162, "oom", "ink", "closed", "visible"),
        (173, 162, "oom", "ink", "survived", "queued"),
        (184, 175, "oom", "ink", "closed", "visible"),
        (198, 190, "crash", "paint", "72", "visible"),
        (199, 191, "crash", "paint", "73", "visible"),
        (200, 199, "crash", "still running", "82", "superseded"),
        (201, 199, "crash", "still running", "83", "visible"),
        (231, 203, "oom", "ink", "closed", "visible"),
        (232, 204, "oom", "ink", "closed", "queued"),
    ]


def variations(seed):
    rng = random.Random(seed)
    events = []
    now = 200
    cases = ["visible", "queued", "rebound", "full", "withdrawn", "superseded",
             "empty", "ipc error", "unknown", "bus error", "bad:0", "bad:04",
             "bad:u 5", "bad:2x", "bad:4294967296"]
    for kind in ("crash", "oom"):
        rng.shuffle(cases)
        for i, case in enumerate(cases):
            app = rng.choice(("tool a", "cobalt", "canvas")) + str(i)
            outcome = rng.choice(("survived", "closed"))
            now += rng.randrange(60, 85)
            for offset, result in [(0, case), (1, "queued"), (59, "visible"), (60, "visible")]:
                detail = outcome if kind == "oom" else str(rng.randrange(500, 50000))
                events.append((now + offset, now + offset - rng.randrange(10), kind, app, detail, result))
    events += [(now+150, now+125, "crash", "last", "211", "largest"),
               (now+151, now+125, "crash", "last", "212", "visible")]
    return events


if __name__ == "__main__":
    reproduce()
    slots()
    replay(series())
    replay(variations(64117))
