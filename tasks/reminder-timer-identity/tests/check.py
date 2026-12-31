"""Exercise the public CLI and replay the actual deferred argv without a user bus."""
import concurrent.futures
import json
import os
import random
import re
import subprocess
import tempfile
import time
from pathlib import Path

CLI = "/app/bin/omarchy-reminder"
ICON = "󰔛"
PREFIX = "omarchy-reminder-"

# Each invocation is a separate process. Serialize only manager calls, never clients.
MANAGER = r'''#!/usr/bin/env python3
import fcntl, json, os, sys
from pathlib import Path

cmd = Path(sys.argv[0]).name
args = sys.argv[1:]
db = Path("manager.json")
with db.open("r+") as file:
    fcntl.flock(file, fcntl.LOCK_EX)
    state = json.load(file)
    jobs = state["jobs"]
    status = 0
    if cmd == "omarchy-notification-send":
        state["notes"].append(args)
    elif cmd == "systemd-run":
        opts = {}
        while args and args[0].startswith("--"):
            key, _, value = args.pop(0).partition("=")
            opts[key] = value
        unit = opts["--unit"]
        assert {"--user", "--quiet", "--collect"} <= opts.keys() and args
        if unit in jobs or state.get("reject"):
            status = 1
        else:
            jobs[unit] = dict(argv=args, delay=opts["--on-active"])
    else:
        assert args.pop(0) == "--user"
        action = args.pop(0)
        if action == "list-timers":
            assert sorted(args) == sorted(["--all", "--no-legend", "--no-pager",
                                           "omarchy-reminder-*.timer"])
            state["lists"] += 1
            for unit, job in jobs.items():
                print("Fri 2032-01-02 14:11:00 UTC 2min left - -", unit + ".timer",
                      job.get("service", unit + ".service"))
            if "arrival" in state:
                unit = state.pop("arrival")
                jobs[unit] = {}
                (Path(os.environ["XDG_RUNTIME_DIR"]) / "omarchy-reminders" /
                 (unit + ".message")).write_text("late")
            status = int(state.get("offline", False))
        elif action == "show":
            assert args[:2] == ["-P", "NextElapseUSecMonotonic"]
            deadline = jobs[args[2].removesuffix(".timer")].get("deadline")
            if deadline:
                print(deadline)
            else:
                status = 1
        elif action == "stop":
            assert args
            for name in args:
                state["attempts"].append(name)
                if name in state.get("busy", []):
                    status = 1
                else:
                    state["stopped"].append(name)
            for unit in list(jobs):
                if all(unit + ext in state["stopped"] for ext in (".timer", ".service")):
                    del jobs[unit]
        else:
            sys.exit(2)
    file.seek(0)
    json.dump(state, file)
    file.truncate()
sys.exit(status)
'''


class Session:
    def __init__(self, root):
        self.root = root
        self.db = root / "manager.json"
        self.messages = root / "run time" / "omarchy-reminders"
        self.messages.mkdir(parents=True)
        for cmd in ("systemctl", "systemd-run", "omarchy-notification-send"):
            path = root / cmd
            path.write_text(MANAGER)
            path.chmod(0o755)
        self.env = dict(os.environ, PATH=f"{root}:" + os.environ["PATH"], HOME=str(root),
                        XDG_RUNTIME_DIR=str(self.messages.parent), TZ="UTC", SECONDS_SINCE_BOOT="90000")
        self.save(dict(jobs={}, notes=[], attempts=[], stopped=[], lists=0))

    def read(self):
        return json.loads(self.db.read_text())

    def save(self, data):
        self.db.write_text(json.dumps(data))

    def files(self):
        return {p.name: p.read_bytes() for p in self.messages.iterdir()}

    def run(self, *args, success=True, deferred=False):
        result = subprocess.run(list(args) if deferred else [CLI, *args], cwd=self.root,
                                env=self.env, capture_output=True, timeout=4)
        assert (result.returncode == 0) == success, (args, result.returncode, result.stderr[-250:])
        assert not (self.root / "expanded").exists(), "message was evaluated as shell code"


def collision(session):
    # A live legacy job owns the exact name that the old CLI would reuse.
    now = int(time.time())
    unit = PREFIX + f"5m-{now}"
    state = session.read()
    state["jobs"][unit] = dict(deadline="25h 5min")
    session.save(state)
    path = session.messages / (unit + ".message")
    path.write_text("first")
    freeze_date(session, now)
    try:
        session.run("5", "second")
    finally:
        assert path.read_text() == "first", "second registration overwrote live legacy label"
    assert len(session.read()["jobs"]) == 2


def freeze_date(session, now):
    date = session.root / "date"
    date.write_text(f"""#!/bin/bash
if [[ $1 == +%s ]]; then
  echo {now}
elif [[ $1 == -d && $2 == +*' minutes' ]]; then
  exec /bin/date -d "@$(({now} + 10#${{2:1:${{#2}}-9}} * 60))" "$3"
else
  exec /bin/date "$@"
fi
""")
    date.chmod(0o755)


def burst(session, seed):
    rng = random.Random(seed)
    minutes = rng.choice([3, 7, 19])
    # Freeze date for the original shell command, including its seconds-based ID.
    now = int(time.time())
    freeze_date(session, now)
    texts = ["", "one", "one", """茶 ' " $(touch expanded) ; *\nline two""", f"last {seed}"]
    rng.shuffle(texts)
    with concurrent.futures.ThreadPoolExecutor(len(texts)) as pool:
        list(pool.map(lambda text: session.run(str(minutes), text), texts))
    state = session.read()
    jobs = state["jobs"]
    assert len(jobs) == len(texts)
    labels = {}
    expected_notes = []
    lines = []
    for unit, job in jobs.items():
        match = re.fullmatch(f"{PREFIX}{minutes}m-([0-9]+)-[a-zA-Z0-9]+", unit)
        assert match and now <= int(match[1]) <= int(time.time())
        assert job["delay"] == f"{minutes}m"
        path = session.messages / (unit + ".message")
        label = path.read_text() if path.exists() else ""
        labels[unit] = label
        title = f"{label} in {minutes} minutes" if label else f"Reminder set for {minutes} minutes"
        at = time.strftime("%H:%M", time.gmtime(int(match[1]) + 60 * minutes))
        display = label or f"{minutes}-min reminder"
        lines.append(f"{display} in 1m 2s ({at.removeprefix('0')})")
        expected_notes.append([ICON, title, f"You'll be reminded at {at}", "-u", "low"])
        job["deadline"] = "1d 1h 1min 2s"
    assert session.files() == {unit + ".message": text.encode()
                               for unit, text in labels.items() if text}
    assert sorted(labels.values()) == sorted(texts)
    assert sorted(state["notes"]) == sorted(expected_notes)
    state["notes"] = []
    session.save(state)
    session.run("show")
    assert session.read()["notes"] == [[ICON, "Upcoming reminders", "\n".join(lines), "-u", "low"]]
    order = list(jobs)
    rng.shuffle(order)
    for unit in order:
        before = session.files()
        before.pop(unit + ".message", None)
        session.run(*jobs[unit]["argv"], deferred=True)
        expected = labels[unit] or f"Your {minutes} minutes are up"
        assert session.read()["notes"][-1] == [ICON, "Reminder", expected, "-u", "critical"]
        assert session.files() == before
    assert len(session.read()["notes"]) == len(order) + 1


def rejected(session):
    state = session.read()
    state["reject"] = True
    session.save(state)
    (session.messages / "omarchy-reminder-5m-123.message").write_text("old")
    before = session.files()
    session.run("5", "new", success=False)
    assert session.files() == before and not session.read()["notes"]
    state["reject"] = False
    session.save(state)
    for invalid in ("0", "-1", "2m", "00"):
        session.run(invalid, success=False)
    assert not session.read()["jobs"] and not session.read()["notes"]
    session.run("08", "two", "words")
    unit, = session.read()["jobs"]
    assert unit.startswith(PREFIX + "8m-") and session.read()["jobs"][unit]["delay"] == "8m"
    assert (session.messages / (unit + ".message")).read_text() == "two words"


def mixed(session, seed):
    rng = random.Random(seed)
    state = session.read()
    jobs = state["jobs"]
    # Each tuple supplies independently calculated display text for a fixed UTC clock.
    rows = [
        ("5m-86340", "1d 1h 1min", "legacy", "legacy in 1m (0:04)"),
        ("3m-36000-x9", "90003.7s", "", "3-min reminder in 3s (10:03)"),
        ("12m-0-771", "25h 2min 5s 8ms", "a\nb", "a\nb in 2m 5s (0:12)"),
        ("7m-123", "90000s", "due", None),
        ("7m-123-N", "89999s", "old", None),
        ("1m-33-Z", None, "gone", None),
    ]
    rng.shuffle(rows)
    owned = []
    lines = []
    for suffix, deadline, text, line in rows:
        unit = PREFIX + suffix
        owned.append(unit)
        jobs[unit] = dict(deadline=deadline)
        if text:
            (session.messages / (unit + ".message")).write_text(text)
        if line:
            lines.append(line)
    jobs[PREFIX + "backup"] = dict(deadline="90007s")
    jobs[PREFIX + "4m-777"] = dict(deadline="90008s", service="other.service")
    for suffix in ("backup", "4m-777", "5m-888-orphan"):
        (session.messages / (PREFIX + suffix + ".message")).write_text("keep")
    session.save(state)
    before = session.files()
    session.run("list")
    state = session.read()
    assert state["notes"] == [[ICON, "Upcoming reminders", "\n".join(lines), "-u", "low"]]
    assert state["jobs"] == jobs and session.files() == before and not state["attempts"]
    victim = PREFIX + "5m-86340"
    late = PREFIX + "5m-86340-new"
    state.update(notes=[], lists=0, busy=[victim + rng.choice([".timer", ".service"])], arrival=late)
    session.save(state)
    session.run("clear", success=False)
    state = session.read()
    assert state["lists"] == 1 and not state["notes"]
    members = {u + ext for u in owned for ext in (".timer", ".service")}
    assert set(state["attempts"]) == members
    assert set(state["jobs"]) == (set(jobs) - set(owned)) | {victim, late}
    for unit in owned:
        if unit != victim:
            before.pop(unit + ".message", None)
    before[late + ".message"] = b"late"
    assert session.files() == before
    state.update(attempts=[], busy=[])
    session.save(state)
    session.run("clear")
    state = session.read()
    assert set(state["attempts"]) == {u + ext for u in (victim, late) for ext in (".timer", ".service")}
    assert state["notes"] == [[ICON, "All reminders have been cleared", "-u", "low"]]
    for unit in (victim, late):
        del before[unit + ".message"]
    assert session.files() == before


def unavailable(session):
    session.run("show")
    session.run("clear")
    state = session.read()
    assert state["notes"] == [[ICON, "Upcoming reminders", "No outstanding reminders", "-u", "low"],
                              [ICON, "All reminders have been cleared", "-u", "low"]]
    unit = PREFIX + "1m-888"
    state.update(offline=True, notes=[], jobs={unit: {}})
    session.save(state)
    path = session.messages / (unit + ".message")
    path.write_text("stay")
    session.run("clear", success=False)
    state = session.read()
    assert not state["notes"] and not state["attempts"] and path.read_text() == "stay"


if __name__ == "__main__":
    cases = [(collision, [None]), (burst, [13, 31]), (rejected, [None]),
             (mixed, [2, 5, 11]), (unavailable, [None])]
    for case, seeds in cases:
        for seed in seeds:
            with tempfile.TemporaryDirectory() as tmp:
                case(Session(Path(tmp)), *([] if seed is None else [seed]))
                print("PASS", case.__name__, seed)
