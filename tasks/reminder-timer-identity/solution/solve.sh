#!/bin/bash
set -eu
cat >/app/bin/omarchy-reminder <<'PY'
#!/usr/bin/env python3
import os
import re
import subprocess
import sys
import uuid
from datetime import datetime
from pathlib import Path
from time import time

directory = Path(os.getenv("XDG_RUNTIME_DIR") or "/tmp") / "omarchy-reminders"
pattern = re.compile(r"omarchy-reminder-([0-9]+)m-([0-9]+)(?:-[a-zA-Z0-9]+)?")
ctl = ["systemctl", "--user"]


def notify(title, body=None):
    args = [body] if body is not None else []
    subprocess.run(["omarchy-notification-send", "󰔛", title, *args, "-u", "low"], check=True)


def schedule(minutes, text):
    created = int(time())
    unit = f"omarchy-reminder-{minutes}m-{created}-{uuid.uuid4().hex}"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (unit + ".message")
    title = f"Reminder set for {minutes} minutes"
    if text:
        with path.open("x") as out:
            out.write(text)
        title = f"{text} in {minutes} minutes"
    try:
        subprocess.run([
            "systemd-run", "--user", "--quiet", "--collect", f"--on-active={minutes}m",
            "--unit=" + unit, "bash", "-c",
            'omarchy-notification-send "󰔛" "Reminder" "$1" -u critical; rm -f -- "$2"',
            "bash", text or f"Your {minutes} minutes are up", path,
        ], check=True)
    except (OSError, subprocess.CalledProcessError):
        if text:
            path.unlink(missing_ok=True)
        raise
    at = datetime.fromtimestamp(created + minutes * 60)
    notify(title, f"You'll be reminded at {at:%H:%M}")


def snapshot():
    rows = subprocess.check_output(ctl + [
        "list-timers", "--all", "--no-legend", "--no-pager", "omarchy-reminder-*.timer"
    ], text=True)
    for row in rows.splitlines():
        fields = row.split()
        if len(fields) < 2:
            continue
        timer, service = fields[-2:]
        unit = timer.removesuffix(".timer")
        match = pattern.fullmatch(unit)
        if match and timer == unit + ".timer" and service == unit + ".service":
            yield timer, service, directory / (unit + ".message"), *map(int, match.groups())


def clear():
    failed = False
    for timer, service, path, _, _ in snapshot():
        results = [subprocess.run(ctl + ["stop", name]).returncode for name in (timer, service)]
        if any(results):
            failed = True
        else:
            path.unlink(missing_ok=True)
    if failed:
        sys.exit(1)
    notify("All reminders have been cleared")


def show():
    uptime = os.getenv("SECONDS_SINCE_BOOT") or Path("/proc/uptime").read_text().split()[0]
    lines = []
    for timer, _, path, minutes, created in snapshot():
        result = subprocess.run(ctl + ["show", "-P", "NextElapseUSecMonotonic", timer],
                                capture_output=True, text=True)
        if result.returncode:
            continue
        scales = {"d": 86400, "h": 3600, "min": 60, "s": 1}
        parts = re.findall(r"(\d+)(?:\.\d+)?(min|ms|us|d|h|s)", result.stdout)
        deadline = sum(int(n) * scales.get(unit, 0) for n, unit in parts)
        left = deadline - int(float(uptime))
        if left <= 0:
            continue
        m, s = divmod(left, 60)
        duration = " ".join(filter(None, [f"{m}m" if m else "", f"{s}s" if s else ""]))
        try:
            label = path.read_text()
        except FileNotFoundError:
            label = ""
        at = datetime.fromtimestamp(created + minutes * 60)
        lines.append(f"{label or f'{minutes}-min reminder'} in {duration} ({at:%-H:%M})")
    notify("Upcoming reminders", "\n".join(lines) or "No outstanding reminders")


args = sys.argv[1:]
if args in (["show"], ["list"]):
    show()
elif args == ["clear"]:
    clear()
elif args and re.fullmatch("[0-9]+", args[0]) and int(args[0]):
    schedule(int(args[0]), " ".join(args[1:]))
else:
    sys.exit("Usage: omarchy-reminder <minutes> [message] | show | clear")
PY
chmod +x /app/bin/omarchy-reminder
