"""Replay synthetic Hyprland snapshots and lines through the two public APIs."""
import copy
import random
import sys

sys.path.insert(0, "/app")
from coach import Lesson
from route import plan


def numbered(n):
    return {"id": n, "name": str(n)}


def check_route(active, rooms, layout, expected):
    before = copy.deepcopy((active, rooms))
    result = plan(active, rooms, layout)
    assert (active, rooms) == before, "plan edited the desktop"
    assert result == expected, (active, rooms, layout, expected, result)


def placement(rng):
    check_route(numbered(20), [], "", {"home": 20, "away": 11, "focus": None})
    console = {"name": "special:qconsole", "windows": 3}
    projector = "0\teDP-1\tPanel\n2\tDP-3\tProjector\n"
    check_route({"name": "notes", "monitor": "DP-3"},
                [console, dict(numbered(21), windows=2)], projector,
                {"home": 22, "away": 23, "focus": 2})
    # Pick the holes first, then synthesize a noisy, unordered census.
    for block in (0, 1, 4, 12):
        for size in range(11):
            free = sorted(rng.sample(range(1, 11), size))
            start = block * 10
            rows = [console, {"name": "draft, v2", "windows": 1}]
            for slot in range(1, 11):
                if slot not in free:
                    rows.append(dict(numbered(start + slot), windows=rng.randint(1, 4)))
                elif rng.choice((False, True)):
                    rows.append(dict(numbered(start + slot), windows=0))
                rows.append(dict(numbered(start + 10 + slot), windows=1))
            rng.shuffle(rows)
            connector = rng.choice(["DP-1", "USB.C[2]", "Wired dock"])
            other = block + 1
            layout = (f"{other}\t{connector}0\t{connector}\n"
                      f"{block}\t{connector}\tExternal\n")
            first = None if size < 2 else {
                "home": start + free[0], "away": start + free[1], "focus": free[0]}
            check_route({"monitor": connector, "name": "draft, v2"}, rows, layout, first)
            if not block:
                for state in ("", layout):
                    check_route({"monitor": "unknown", "name": "notes"}, rows, state, first)
            for here in range(1, 11):
                active = dict(numbered(start + here), monitor=connector + "0")
                expected = first
                if size >= 2 and here in free:
                    following = min((f for f in free if f > here), default=min(free))
                    expected = {"home": start + here, "away": start + following, "focus": None}
                check_route(active, rows, layout, expected)


def walk(rng, home, away, named, cross, noisy):
    base = rng.choice([0, 10, 30, 110])
    route = {"home": base + home, "away": base + away, "focus": None}
    target = base + 20 if cross else base
    active = {"name": "ideas, final"} if named else numbered(base + home)
    near = {"name": "ideas, final 2"} if named else numbered(base + 10 + home)
    addresses = [f"{n:x}" for n in rng.sample(range(256, 65536), 5)]
    one, two, wrong, hidden, moved = addresses
    clients = [{"workspace": desk, "address": "0x" + address} for desk, address in
               [(near, wrong), (dict(active), one), (dict(active), two)]]
    if noisy:
        clients.append({"workspace": {"name": "special:qconsole"}, "address": "0x" + hidden})
    rng.shuffle(clients)
    close = "closewindow>>" + rng.choice([one, two])
    move = f"movewindowv2>>{moved},{target + away},Desktop, away"
    back = f"workspacev2>>{target + home},Home"
    history = [close, move, back] if noisy else []
    before = copy.deepcopy((route, active, clients, history))
    lesson = Lesson(route, active, clients, history)
    assert (route, active, clients, history) == before, "arming edited the desktop"

    def expect(stage, *lines):
        history.extend(lines)
        original = history.copy()
        actual = lesson.poll(history)
        assert actual == stage, (route, active, lines, stage, actual)
        assert history == original, "poll consumed the shared log"

    expect("close")
    if noisy:
        # The compositor refreshed the caller's objects after the close prompt.
        clients[:] = [{"workspace": dict(active), "address": "0x" + wrong}]
        active.clear()
        active.update(near)
        expect("close", "closewindow>>" + wrong, "closewindow>>" + hidden,
               "openwindow>>" + one, move, back)
        expect("move", close, move, back)
        expect("move")
        prefix = f"movewindowv2>>{moved},"
        expect("move", "movewindowv2>>", "movewindowv2>>," + str(away) + ",away",
               prefix + str(away), prefix + str(away) + ",",
               prefix + "special:minimized,special:minimized", prefix + f"desk,{away}",
               prefix + f"{home},{away}", prefix + f"+{away},alias",
               prefix + f" {away},title", prefix + "0,zero",
               prefix + str(away).translate(str.maketrans("0123456789", "０１２３４５６７８９")) + ",wide",
               f"workspacev2>>{away},away")
        expect("back", "noise", move, back)
        expect("back")
        expect("back", "workspacev2>>notes,notes", "workspacev2>>special:q,special:q",
               "workspacev2>>", f"workspacev2>>{home}", f"workspacev2>>{away},{home}",
               f"workspacev2>>-{10 - home},negative", "workspacev2>>0,zero",
               f"workspace>>{home},home", prefix + f"{home},home")
    else:
        expect("move", close)
        expect("back", move)
    expect("done", back)
    expect("done", close, move, back)


rng = random.Random(25979)
placement(rng)
walk(rng, 1, 2, False, False, False)
for slot in range(1, 11):
    for other in range(1, 11):
        if slot != other:
            walk(rng, slot, other, False, True, True)
            walk(rng, slot, other, True, rng.choice((True, False)), True)
print("All workspace plans and 181 lesson replays passed.")
