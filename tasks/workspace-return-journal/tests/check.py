"""Replay redocks, including a fresh callback after each refused dispatch."""

import itertools
import json
import runpy
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

APP = Path("/app")
sys.path.insert(0, str(APP))
from compositor import Busy, Desk


class Display(Desk):
    def __init__(self, *args):
        super().__init__(*args)
        self.calls = []
        self.busy = False

    def _attempt(self, target, operation, *args):
        if self.busy:
            raise AssertionError("dispatch continued after Busy")
        try:
            operation(*args, target)
            self.calls.append((operation.__name__, target))
        except Busy:
            self.busy = True
            raise

    def rename(self, source, target):
        self._attempt(target, super().rename, source)

    def send(self, address, target):
        self._attempt(target, super().send, address)

    def vacate(self, target):
        if self.busy:
            raise AssertionError("vacated another slot after Busy")
        super().vacate(target)


def contents(slots):
    return {k: (kind, Counter(groups)) for k, (kind, groups) in slots.items()}


class Redock(unittest.TestCase):
    def exercise(self, layout, loans, expected, *, first=11, grouping=True,
                 reserved=None, reject=None, groups=None):
        # The expected placements are fixture data, independent of the mover.
        # Upper case P and T are empty placeholders. X has unrelated windows.
        self.assertEqual(len(layout), 10)
        start = {1: ("temporary", [("browser",)]), -2: ("special", [("scratch",)])}
        for slot, code in enumerate(layout, first):
            if code in "PT":
                start[slot] = ("persistent" if code == "P" else "temporary", [])
            elif code == "X":
                start[slot] = ("persistent", [(f"resident-{slot}",)])
            else:
                self.assertEqual(code, ".")
        pending = {}
        placed = {}
        for source, offset in loans:
            pinned = (reserved or {}).get(source)
            dest = None if pinned is None else first + pinned
            if dest is not None and start.get(dest, (None,))[0] == "persistent":
                start[dest][1].append((f"previous-{source}", f"tab-{source}"))
            pending[str(source)] = [first + offset, dest]
            start[source] = ("temporary", [
                (f"editor-{source}", f"docs-{source}"), (f"shell-{source}",),
                (f"mail-{source}", f"chat-{source}", f"git-{source}")])
            if groups is not None:
                start[source] = ("temporary", groups[source])
            if source in expected:
                placed[source] = first + expected[source]

        after = contents(start)
        transfers = Counter()
        for source, target in placed.items():
            kind, groups = after.pop(source)
            if target in after and after[target][0] == "persistent":
                after[target][1].update(groups)
                transfers["send", target] += groups.total()
            else:
                after[target] = (kind, groups)
                transfers["rename", target] += 1
        done = {k: v for k, v in pending.items() if int(k) not in placed}
        focus = ("browser", first + layout.index("X") if "X" in layout else first)
        with tempfile.TemporaryDirectory(prefix="output state ") as temp:
            path = Path(temp) / "merged.json"
            path.write_text(json.dumps(pending))
            actual = Counter()

            def invoke(before, fault=None):
                disp = Display(first, before, focus, grouping, fault)
                callback = runpy.run_path(str(APP / "restore.py"))["restore"]
                ok = callback(disp, path)
                self.assertIs(ok, fault is None)
                self.assertEqual(disp.busy, fault is not None)
                self.assertEqual(disp.focus(), focus)
                self.assertIs(disp.grouping(), grouping)
                self.assertEqual(list(Path(temp).iterdir()), [path])
                actual.update(disp.calls)
                return disp.slots(), json.loads(path.read_text())

            current = start
            if reject is not None:
                current, remaining = invoke(current, reject)
                self.assertEqual(actual.total(), reject)
                self.assertEqual(set(remaining), {k for k in pending if int(k) in current})
                for key, (old, binding) in remaining.items():
                    source = int(key)
                    self.assertEqual(old, pending[key][0])
                    if binding is not None or pending[key][1] is not None or (
                            len(current[source][1]) < len(start[source][1])):
                        self.assertEqual(binding, placed[source])
                for slot in start.keys() - set(placed) - set(placed.values()):
                    self.assertEqual(current[slot], start[slot])
                # A retry gets a fresh module, compositor object and JSON read.
            for _ in range(2):
                current, remaining = invoke(current)
                self.assertEqual(remaining, done)
                self.assertEqual(contents(current), after)
                self.assertEqual(actual, transfers)

    def test_original_regression(self):
        self.exercise("PPPP......", [(2, 0), (3, 1)], {2: 0, 3: 1})

    def test_reconnect_matrix(self):
        # Source 2 wants the occupied first slot. Its fallback would steal
        # source 3's original. Vary how the three usable slots materialize.
        for cells in itertools.product(".PT", repeat=3):
            for order in itertools.permutations([(2, 0), (3, 1), (9, 3)]):
                with self.subTest(cells=cells, order=order):
                    self.exercise("X" + "".join(cells) + "XXXXXX", order,
                                  {2: 2, 3: 1, 9: 3}, first=31)

    def test_fallback_priority_and_overflow(self):
        for mode in (True, False):
            self.exercise("XPTX.PXXXP", [(10, 3), (6, 7), (2, 0)],
                          {2: 1, 6: 5, 10: 9}, grouping=mode)
            self.exercise("XXPX.XXXXX", [(10, 7), (4, 0), (3, 1), (2, 8)],
                          {2: 2, 3: 4}, grouping=mode)
            self.exercise("XXXXXXXXXX", [(3, 2)], {}, grouping=mode)
            self.exercise("P.T.P.....", [], {}, grouping=mode)

    def test_variable_populations(self):
        for n in (1, 2, 5):
            for order in (False, True):
                team = [(f"0x{group:x}",) if group % 2 else
                        tuple(f"0x{group:x}c{member}" for member in range(4))
                        for group in range(n)]
                if order:
                    team.reverse()
                for fault in [None, *range(n + 1)]:
                    with self.subTest(size=n, reverse=order, refused=fault):
                        self.exercise("PX.TXXXXXX", [(3, 0), (4, 3)], {3: 0, 4: 3},
                                      groups={3: team, 4: [("0xaf",)]}, reject=fault)

    def test_reservations(self):
        # A pending rename owns an absent slot, even before the first move.
        self.exercise("X.PTXXXXXX", [(3, 1), (4, 2), (5, 0)],
                      {3: 3, 4: 2, 5: 1}, reserved={5: 1}, first=21)
        self.exercise("XPP.XXXXXX", [(6, 0), (8, 3), (3, 1)],
                      {6: 1, 8: 3, 3: 2}, reserved={6: 1}, first=51)

    def test_every_interruption_boundary(self):
        # Six grouped moves, a placeholder and an unallocated ID.
        for grouping in (False, True):
            for index in range(8):
                with self.subTest(grouping=grouping, rejected=index):
                    self.exercise("PPT.XXXXXX", [(5, 0), (7, 2), (4, 1), (8, 3)],
                                  {5: 0, 7: 2, 4: 1, 8: 3}, grouping=grouping,
                                  reject=index)

    def test_interrupted_adoption(self):
        for index in range(7):
            with self.subTest(rejected=index):
                self.exercise("XPP.XXXXXX", [(9, 0), (6, 1), (10, 9)],
                              {6: 1, 9: 2, 10: 3}, reject=index)


if __name__ == "__main__":
    unittest.main()
