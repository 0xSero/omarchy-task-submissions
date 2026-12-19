import sys
from itertools import permutations

sys.path.insert(0, "/app")
from tray import replay


def trace(*steps):
    # Check every prefix so an action at the wrong time cannot pass.
    events, expected = [], []
    for event, *actions in steps:
        events.append(event)
        expected.extend(actions)
        sample = events.copy()
        actual = replay(sample)
        assert sample == events, "Changed event history"
        assert actual == expected, (events, actual, expected)


assert replay([]) == []
for index, (a, b, c) in enumerate(permutations(["chat", "mail agent", "updater"])):
    w, v, z = (f":1.{index * 10 + n}" for n in range(3))
    first, next_bar = ("owner", w), ("owner", v)
    want, start = ("login", a), ("start", a)
    live, new = ("live", a, "p1"), ("live", a, "p2")
    reg = ("register", a, "p1", w)
    again = ("register", a, "p1", v)
    trace((first,), (want, start), (want,), (live, reg), (live,),
          (want,), (first,), (next_bar, again), (("lost", w),),
          (new, ("register", a, "p2", v)), (("exit", a, "p1"),),
          (want,), (("exit", a, "p2"),), (("owner", z),), (want, start))

    # Vary duplicate trigger count and delay, including zero delay.
    trace(*([(want,)] * (index + 1)), (first, start), (("lost", w),),
          (want,), (next_bar,), (want,), (live, again), (next_bar,))
    trace((want,), (live,), (first, reg), (("lost", w),),
          (("exit", a, "p1"),), (next_bar,), (want, start))
    trace((live,), (("live", b, "q"),), (("login", c),),
          (first, *sorted([reg, ("register", b, "q", w)]), ("start", c)),
          (("lost", w),), (("live", c, "s"),), (("exit", b, "q"),),
          (next_bar, *sorted([again, ("register", c, "s", v)])))
    trace((want,), (("login", b),), (want,), (("login", c),),
          (first, start, ("start", b), ("start", c)),
          (("live", b, "x"), ("register", b, "x", w)), (want,),
          (("lost", w),), (live,), (("lost", w),),
          (next_bar, *sorted([again, ("register", b, "x", v)])))
