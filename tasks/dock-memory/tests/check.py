"""Frozen synthetic histories. Derive expectations from persistent intent only."""
from copy import deepcopy
from itertools import product
import json
import runpy

def verify(fn):
    laptop = "eDP-1"
    steps = 0
    def history(frames):
        nonlocal steps
        choices = {"1": "A", "01": "B", "日 報": "", "chat": "L"}
        state = {w: {"home": s, "now": laptop} for w, s in choices.items()}
        for ext, requests in frames:
            outputs = {laptop: "L", **ext}
            for w, p in requests:
                if w in choices and outputs.get(p) and list(outputs.values()).count(outputs[p]) == 1:
                    choices[w] = outputs[p]
            expected = {}
            for w, s in choices.items():
                hits = [p for p in outputs if s and outputs[p] == s]
                expected[w] = {"home": s, "now": hits[0] if len(hits) == 1 else laptop}
            for moves in (requests, []):
                args = (state, outputs, moves)
                before = deepcopy(args)
                result = fn(*args)
                if args != before or result != expected:
                    raise AssertionError((steps, before, expected, result))
                state = json.loads(json.dumps(result))
                steps += 1

    dock = {"DP-1": "A", "DP-2": "B"}
    swap = {"DP-1": "B", "DP-2": "A"}
    # Same visible parking, distinct future intent.
    for moves in ([], [["1", laptop]]):
        history([(dock, []), ({}, []), ({}, moves), (swap, []), (dock, [])])
    history([(dock, []), (swap, []), ({"DP-2": "A", "HDMI": "A"}, []),
             ({"HDMI": "A"}, [["01", "HDMI"]]), ({}, []), (dock, [])])
    for left, right in product((None, "", "A", "B", "C"), repeat=2):
        ports = {p:s for p,s in zip(("USB-C", "DP-1"), (left, right)) if s is not None}
        for target in (laptop, "USB-C", "DP-1", "gone"):
            moves = [["1", laptop], ["1", target], ["1", "gone"],
                     ["unknown", laptop], ["日 報", target]]
            history([(dock, []), (ports, moves), ({}, []), (swap, []),
                     ({"HDMI": "C"}, []), (ports, [])])
    return steps

if __name__ == "__main__":
    print("Validated transitions:", verify(runpy.run_path("/app/desk.py")["reconcile"]))
