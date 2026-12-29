"""Replay independent shortcut snapshots. Expected folders are assigned at construction."""

import json
import random
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from importlib import import_module
from itertools import product
from pathlib import Path

APP = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(APP))
ticket = import_module("ticket")

FILES = {"kind": "files"}
ARGS = ["--app-id=Editor", "-e", "nvim", "--dir=child", "a b", "", "$(date)"]
TERM = {"kind": "terminal", "args": ARGS}
OUTER, TAB, OTHER, NOTES, OVERRIDE = (
    "/mnt/Work",
    "/mnt/Work/A & B",
    "/personal/A & B",
    "/notes",
    "/images [v4]",
)
HOME = "/home/lee"


def pane(path, **updates):
    return dict(
        {
            "socket": "/run/desk",
            "session": "$1",
            "path": path,
            "window_active": 1,
            "pane_active": 1,
            "dead": 0,
        },
        **updates,
    )


def snapshot():
    window = {"app": "terminal", "tty": "/dev/pts/4", "foreground": 80, "cwd": OUTER}
    client = {"tty": window["tty"], "pid": 80, "session": "$1", "socket": "/run/desk"}
    return {
        "home": HOME,
        "focus": "55",
        "directories": [HOME, OUTER, TAB, OTHER, NOTES, OVERRIDE],
        "windows": {
            "55": window,
            "56": {"app": "folio", "cwd": NOTES},
            "57": {"app": "browser", "cwd": OTHER},
        },
        "clients": [client],
        "panes": [pane(TAB)],
    }


def command(req, folder):
    if req["kind"] == "files":
        return ["omarchy-launch-app", "--", "folio", folder]
    return ["xdg-terminal-exec", "--dir=" + folder] + req.get("args", [])


def freeze(frame, req):
    # The desktop queue owns its own data. A worker can receive the job much later.
    return json.loads(json.dumps(ticket.capture(frame, req), allow_nan=False))


class Shortcuts(unittest.TestCase):
    def check(self, frame, req, expected, now=None):
        if now is None:
            now = deepcopy(frame)
        before = deepcopy((frame, req))
        order = freeze(frame, req)
        self.assertEqual((frame, req), before)
        original = deepcopy((order, now))
        self.assertEqual(ticket.dispatch(order, now), command(req, expected))
        self.assertEqual((order, now), original)

    def test_two_servers_hidden_windows_and_split_panes(self):
        f = snapshot()
        c = f["clients"][0]
        f["clients"].extend(
            [
                dict(c, pid=89, socket="/run/old"),  # TTY reused
                dict(c, tty="/dev/pts/40", session="$10"),  # same PID, wrong TTY
            ]
        )
        f["panes"].extend(
            [
                pane(OTHER, socket="/run/old"),
                pane(OTHER, session="$10"),
                pane(OTHER, pane_active=0),
                pane(OTHER, window_active=0),
                pane(OTHER, socket="/run/desk-2"),
            ]
        )
        rng = random.Random(113)
        for _ in range(72):
            rng.shuffle(f["clients"])
            rng.shuffle(f["panes"])
            for req in FILES, TERM:
                self.check(f, req, TAB)

    def test_four_attached_clients(self):
        # Two servers, each with two sessions. Both servers issue $0 and $1.
        rng = random.Random(508)
        for layout in range(16):
            f = dict(snapshot(), windows={}, clients=[], panes=[])
            wanted = {}
            for i, key in enumerate(rng.sample(range(1001, 9001), 4)):
                pid, tty, fg = str(key), f"/dev/pts/{i + layout}", 313 + i
                server = f"/tmp/tmux-{layout}/desk {i // 2}"
                session = "$" + str(i % 2)
                path = f"/mnt/project {rng.randrange(1000000)}"
                f["windows"][pid] = {"app": "terminal", "tty": tty, "foreground": fg, "cwd": OUTER}
                f["clients"].append({"tty": tty, "pid": fg, "session": session, "socket": server})
                f["panes"].append(pane(path, socket=server, session=session))
                f["panes"].append(pane(NOTES, socket=server, session=session, window_active=0))
                f["directories"].append(path)
                wanted[pid] = path
            rng.shuffle(f["clients"])
            rng.shuffle(f["panes"])
            f["focus"] = next(iter(wanted))
            for pid, path in wanted.items():
                self.check(f, dict(FILES, pid=pid), path)
                self.check(dict(f, focus=pid), TERM, path)

    def test_conflicting_or_stale_rows(self):
        c = snapshot()["clients"][0]
        for clients, panes in [
            ([], [pane(TAB)]),
            ([dict(c, pid=81)], [pane(TAB)]),
            ([dict(c, tty="/dev/pts/40")], [pane(TAB)]),
            ([c, dict(c, socket="/run/lost")], [pane(TAB)]),
            ([c], []),
            ([c], [pane(TAB, session="$10")]),
            ([c], [pane(TAB, socket="/run/desktop")]),
            ([c], [pane(TAB, dead=1)]),
            ([c], [pane(TAB, window_active=0), pane(OTHER, pane_active=0)]),
            ([c], [pane(TAB), pane(OTHER)]),
            ([c], [pane(TAB), pane("/no/such/path")]),
            ([c], [pane(OTHER, dead=1), pane(TAB)]),
            ([c], [pane(TAB, dead=1), pane(OTHER, window_active=0)]),
            ([c], [pane("")]),
        ]:
            with self.subTest(clients=clients, panes=panes):
                f = dict(snapshot(), clients=clients, panes=panes)
                self.check(f, FILES, OUTER)
                self.check(f, TERM, OUTER)

    def test_outer_folders_other_apps_and_pid_override(self):
        f = snapshot()
        f["focus"] = "56"
        for req in FILES, TERM, {"kind": "terminal"}:
            self.check(f, req, NOTES)
            self.check(f, dict(req, pid="55"), TAB)
            self.check(f, dict(req, pid="56"), NOTES)
            self.check(f, dict(req, pid="57"), HOME)
            self.check(f, dict(req, pid="404"), HOME)
            self.check(f, dict(req, pid="404", dir=OVERRIDE), OVERRIDE)
        self.check(f, dict(TERM, dir=OVERRIDE), OVERRIDE)
        self.check(f, dict(TERM, pid="55", dir=""), TAB)
        self.check(f, dict(FILES, pid="55", dir=OVERRIDE), OVERRIDE)
        work = deepcopy(f)
        work["windows"]["55"]["cwd"] = "/gone"
        self.check(work, dict(FILES, pid="55"), TAB)
        self.check(f, dict(FILES, pid="56", dir="/not-mounted"), NOTES)
        f["focus"] = "57"
        self.check(f, FILES, HOME)
        f["focus"] = "gone"
        self.check(f, TERM, HOME)
        f["clients"].clear()
        self.check(f, dict(TERM, pid="55"), OUTER)
        f["directories"].remove(NOTES)
        self.check(f, dict(FILES, pid="56"), HOME)

    def test_folder_lifetime(self):
        # Each step can have any subset of these three directories.
        choices = [OVERRIDE, TAB, OUTER]
        for flags in product([False, True], repeat=6):
            f, later = snapshot(), snapshot()
            later["home"] = "/home/new"
            for frame, mask in ((f, flags[:3]), (later, flags[3:])):
                frame["directories"] = [frame["home"], OTHER]
                frame["directories"].extend(p for p, live in zip(choices, mask) if live)
            expected = later["home"]
            for i in (2, 1, 0):
                if flags[i] and flags[i + 3]:
                    expected = choices[i]
            for action in (FILES, TERM):
                with self.subTest(flags=flags, kind=action["kind"]):
                    self.check(f, dict(action, dir=OVERRIDE), expected, later)

    def test_later_focus_and_window_reuse(self):
        f, moved = snapshot(), snapshot()
        moved["focus"] = "56"
        moved["windows"]["55"] = {"app": "folio", "cwd": OTHER}
        moved["panes"] = [pane(OTHER)]
        self.check(f, FILES, TAB, moved)
        self.check(f, dict(TERM, pid="55"), TAB, moved)
        self.check(f, dict(TERM, pid="56"), NOTES, dict(moved, windows={}))
        self.check(
            f,
            dict(FILES, pid="700"),
            HOME,
            dict(moved, windows={"700": {"app": "folio", "cwd": OTHER}}),
        )
        self.check(f, TERM, TAB, dict(moved, focus="55", windows=f["windows"]))

    def test_paths_are_literal_arguments(self):
        names = [
            "/",
            "/x/ ",
            "/[a]*",
            "/Café #1",
            "/Cafe\u0301 #1",
            "/x/%2F",
            "/mnt/O'Reilly\tOne\nTwo",
            "/x/$(printf X)",
            "/x/a:b=/c",
            "/x/A",
            "/x/a",
        ]
        f = snapshot()
        f["directories"].extend(names)
        for path in names:
            f["panes"] = [pane(path)]
            self.check(f, FILES, path)
            self.check(f, dict(TERM, args=[path, "--", "--dir=" + OTHER, "", "\n "]), path)
        for path in ("", "../mnt", "~/Documents", "file:///x", "data"):
            f["directories"].append(path)
            self.check(f, dict(TERM, dir=path), names[-1])
            f["panes"] = [pane(path)]
            self.check(f, FILES, OUTER)
            f["panes"] = [pane(names[-1])]
        f["windows"]["56"]["cwd"] = "data"
        self.check(f, dict(FILES, pid="56"), HOME)

    def test_reordered_queue_in_a_fresh_process(self):
        # The same window and terminal client move through many different projects.
        rng = random.Random(4417)
        batch, expected = [], []
        for i in range(32):
            f = snapshot()
            active = f"/mnt/drive {rng.randrange(100000)}/job [#{i}]"
            f["panes"] = [pane(active)]
            f["directories"].append(active)
            action = FILES.copy() if i % 2 else dict(TERM, args=["sh", "-c", f"echo {i}"])
            later = dict(snapshot(), focus="56")
            if i % 5:
                later["directories"].append(active)
            batch.append([freeze(f, action), later])
            expected.append(command(action, active if i % 5 else OUTER))
        schedule = list(range(len(batch)))
        rng.shuffle(schedule)
        with tempfile.TemporaryDirectory() as temp:
            out = Path(temp, "result.json")
            subprocess.run(
                [sys.executable, "-I", "-B", __file__, str(APP), "--resume", str(out)],
                input=json.dumps([batch[i] for i in schedule]).encode(),
                check=True,
                timeout=20,
            )
            self.assertEqual(json.loads(out.read_bytes()), [expected[i] for i in schedule])


if __name__ == "__main__":
    if sys.argv[2] == "--resume":
        orders = json.load(sys.stdin)
        result = [ticket.dispatch(order, now) for order, now in orders]
        Path(sys.argv[3]).write_text(json.dumps(result), encoding="ascii")
    else:
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(Shortcuts)
        result = unittest.TextTestRunner(verbosity=2).run(suite)
        if (
            not result.wasSuccessful()
            or result.testsRun != suite.countTestCases()
            or result.skipped
        ):
            sys.exit(1)
        Path(sys.argv[2]).write_text("1\n", encoding="ascii")
