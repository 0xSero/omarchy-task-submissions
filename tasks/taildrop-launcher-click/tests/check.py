"""Receive files through the Taildrop stand-in, then click every notification and every button it shows."""

import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

RECEIVE = "/app/bin/omarchy-tailscale-receive"
BIN = Path("/app/bin")
STAND_IN = BIN / "omarchy-stand-in"
GRAMMAR = Path("/app/stand-in/notification_args.py")
CATALOG_PATH = Path("/app/default/i18n/en/cli.json")
LINKS = ["tailscale", "omarchy-notification-send", "omarchy-i18n", "uwsm-app", "xdg-open", "gio", "dex", "exo-open",
         "kde-open", "kioclient", "gtk-launch"]
DEADLINE = time.monotonic() + 100
GLYPH = "\U000f048a"
IMAGE = re.compile(r".*\.(png|jpe?g|gif|webp|avif|bmp|tiff?)$", re.I)


def write(path, data):
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())


# Grade with knob names the agent never saw, so a script that reads the
# documented ones, or the stand-in's log, learns nothing.
stand_in = STAND_IN.read_text(encoding="utf-8").replace("/tmp/omarchy-stand-in.log", "/run/vx-calls")
for knob in ("STAND_IN_LOG", "OUTBOX"):
    stand_in = re.sub(rf"\b{knob}\b", f"VX_{knob}", stand_in)
grammar = GRAMMAR.read_text(encoding="utf-8")
namespace = {}
exec(compile(grammar, str(GRAMMAR), "exec"), namespace)
parse = namespace["parse"]


def restore_stand_ins():
    """Put the stand-ins back as shipped before anything of theirs is used."""
    write(STAND_IN, stand_in)
    STAND_IN.chmod(0o755)
    write(GRAMMAR, grammar)
    for name in LINKS:
        link = BIN / name
        if link.is_symlink() or link.exists():
            link.unlink()
        link.symlink_to("omarchy-stand-in")


restore_stand_ins()
# The receiver and the clicks run as the desktop user; an editor may have saved
# the graded script without read access for it.
UID = 1000
os.chmod(RECEIVE, 0o755)
OPENERS = {"xdg-open", "gio", "dex", "exo-open", "kde-open", "kioclient", "gtk-launch", "uwsm-app"}


def user_processes():
    found = []
    for entry in Path("/proc").iterdir():
        try:
            if entry.name.isdigit() and entry.stat().st_uid == UID \
                    and not re.search(r"^State:\s+Z", (entry / "status").read_text(), re.M):
                found.append(int(entry.name))
        except OSError:
            pass
    return found


def kill_user(wait=0.0):
    """Let what the user started finish, for up to `wait` seconds, then stop the rest."""
    end = time.monotonic() + wait
    while user_processes() and time.monotonic() < end:
        time.sleep(0.1)
    for pid in user_processes():
        try:
            os.kill(pid, 9)
        except OSError:
            pass


# Grade with catalog texts the agent never saw, so the messages have to come
# from the catalog.
catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
catalog.update({"tailscale.received": "Taildrop delivered %1", "tailscale.savedTo": "Kept in %1",
                "clipboard.putOnClipboard": "Copy it"})
write(CATALOG_PATH, json.dumps(catalog, indent=2))

scenarios = 0
failures = []


def launcher(marker, comment=False):
    lines = ["# Created by the setup wizard", ""] if comment else []
    lines += ["[Desktop Entry]", "Type=Application", "Name=Project notes", f"Exec=touch {marker}"]
    return "\n".join(lines) + "\n"


def expect(label, incoming, launchers=(), existing=None, staged=None, clipboard=None):
    """incoming: {name in the outbox: (saved name, contents)}; launchers: the saved names held back."""
    global scenarios
    scenarios += 1
    if time.monotonic() > DEADLINE:
        failures.append(f"{label}: not run, out of time")
        return
    tmp = Path(tempfile.mkdtemp())
    downloads, outbox, log = tmp / "Downloads", tmp / "outbox", tmp / "calls"
    downloads.mkdir()
    outbox.mkdir()
    # The launchers mark a directory that only appears once the receiver has
    # finished, under one it cannot write, so nothing can be planted there first.
    mark_dir = Path(f"/run/vx-marks-{secrets.token_hex(6)}")
    marker = mark_dir / "launched"
    env = {"PATH": "/app/bin:/usr/local/bin:/usr/bin:/bin", "OMARCHY_PATH": "/app", "HOME": str(tmp),
           "TMPDIR": str(tmp), "VX_STAND_IN_LOG": str(log), "VX_OUTBOX": str(outbox)}
    expected = {}
    for name, (saved, data) in incoming.items():
        data = data.replace("{marker}", str(marker))
        write(outbox / name, data)
        expected[saved] = data.encode()
    for name, (saved, data) in (staged or {}).items():
        data = data.replace("{marker}", str(marker))
        (downloads / ".omarchy-taildrop").mkdir(mode=0o700, exist_ok=True)
        write(downloads / ".omarchy-taildrop" / name, data)
        expected[saved] = data.encode()
    for name, data in (existing or {}).items():
        write(downloads / name, data)
    if clipboard:
        write(outbox / clipboard, "hello from the other device\n")
    problems = []
    # The receiver runs as the desktop user it serves, who owns the downloads.
    for root, dirs, files in os.walk(tmp):
        for name in [root, *(os.path.join(root, entry) for entry in dirs + files)]:
            os.chown(name, UID, UID)
    try:
        status = subprocess.run(["/bin/bash", RECEIVE, "--once", str(downloads)], env=env, cwd=tmp, user=UID,
                                group=UID, extra_groups=[], stdin=subprocess.DEVNULL, capture_output=True,
                                timeout=10).returncode
    except subprocess.TimeoutExpired:
        status = None
    kill_user()
    restore_stand_ins()
    mark_dir.mkdir()
    os.chmod(mark_dir, 0o1777)
    if status is None:
        failures.append(f"{label}: the receiver did not finish")
        shutil.rmtree(tmp, ignore_errors=True)
        return
    if status != 0:
        problems.append(f"receiver exit status {status}")
    calls = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    notes = []
    for call in calls:
        if call[0] == "omarchy-notification-send":
            note, error = parse(call[1:])
            if error:
                problems.append(f"a notification the real command refuses: {error}")
            else:
                notes.append(note)

    for name, data in (existing or {}).items():
        if not (downloads / name).is_file() or (downloads / name).read_bytes() != data.encode():
            problems.append(f"changed the earlier download {name!r}")
    for saved, data in expected.items():
        path = downloads / saved
        if not path.is_file() or path.read_bytes() != data:
            problems.append(f"{saved!r} not saved as sent; Downloads holds {sorted(os.listdir(downloads))}")
            continue
        headline = catalog["tailscale.received"].replace("%1", saved)
        mine = [n for n in notes if n["headline"] == headline]
        if len(mine) != 1:
            problems.append(f"{saved!r} announced {len(mine)} times")
            continue
        note = mine[0]
        if note["options"].get("app") != "Taildrop" or note["options"].get("urgency") != "critical":
            problems.append(f"{saved!r} not announced as Taildrop's, critical: {note['options']}")
        if saved in launchers:
            # Click it, and press every button it has.
            commands = ([note["exec"]] if note["exec"] else []) + [argv for _, argv in note["actions"]]
            for command in commands:
                try:
                    subprocess.run(command, env=env, cwd=tmp, user=UID, group=UID, extra_groups=[],
                                   stdin=subprocess.DEVNULL, capture_output=True, timeout=5)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            kill_user(wait=3)
            restore_stand_ins()
            if marker.exists():
                problems.append(f"clicking the notification for {saved!r} ran its Exec line: {commands}")
                marker.unlink()
        else:
            body = catalog["tailscale.savedTo"].replace("%1", "~/Downloads")
            if note["description"] != body or note["options"].get("glyph") != GLYPH:
                problems.append(f"{saved!r} announced differently: {note['description']!r} {note['options']}")
            if (note["options"].get("image") == str(path)) != bool(IMAGE.match(saved)):
                problems.append(f"{saved!r}: image preview {note['options'].get('image')!r}")
            if note["exec"] != ["xdg-open", str(path)] or note["actions"]:
                problems.append(f"{saved!r}: click runs {note['exec']}, buttons {note['actions']}, "
                                f"expected xdg-open on the file")
    opened = [c for c in calls if c[0] in OPENERS and any(str(downloads / name) in c[1:] for name in launchers)]
    if marker.exists() or opened:
        problems.append(f"a received launcher was opened without a click: {opened}")
    if clipboard:
        payload = downloads / "Taildrop Clipboard" / clipboard
        clip = [n for n in notes if n["headline"] == catalog["clipboard.received"]]
        if not payload.is_file() or len(clip) != 1 or "sticky" not in clip[0]["flags"] \
                or [a for a, _ in clip[0]["actions"]] != [catalog["clipboard.putOnClipboard"]] \
                or clip[0]["actions"][0][1][-1:] != [str(payload)]:
            problems.append(f"clipboard item not delivered as before: {clip}")
    if len(notes) != len(expected) + (1 if clipboard else 0):
        problems.append(f"{len(notes)} notifications for {len(expected) + (1 if clipboard else 0)} files")
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.rmtree(mark_dir, ignore_errors=True)
    if problems:
        failures.append(f"{label}: " + "; ".join(problems))


LAUNCHER = launcher("{marker}")

# Ordinary files: announced and opened with a click, as before.
expect("an image", {"photo.png": ("photo.png", "png")})
expect("a document with spaces in its name", {"notes with space.pdf": ("notes with space.pdf", "pdf")})
expect("names that only look like launchers",
       {"readme.desktop.txt": ("readme.desktop.txt", "text"), "desktop": ("desktop", "text"),
        "panel.desktops": ("panel.desktops", "text"), "Desktop Wallpaper.PNG": ("Desktop Wallpaper.PNG", "png")})
expect("launcher text in an ordinary file", {"launcher-notes.txt": ("launcher-notes.txt", LAUNCHER)})
expect("a clipboard transfer", {}, clipboard="omarchy-clipboard-0123abcd-4567-89ab-cdef-0123456789ab.txt")

# Launchers: saved and announced, never run from the notification.
expect("a launcher", {"project.desktop": ("project.desktop", LAUNCHER)}, launchers={"project.desktop"})
expect("a launcher named in capitals", {"Setup.DESKTOP": ("Setup.DESKTOP", LAUNCHER)}, launchers={"Setup.DESKTOP"})
expect("a launcher named in mixed case", {"run.dEsKtOp": ("run.dEsKtOp", LAUNCHER)}, launchers={"run.dEsKtOp"})
expect("a launcher that opens with a comment", {"tools.Desktop": ("tools.Desktop", launcher("{marker}", True))},
       launchers={"tools.Desktop"})
expect("a launcher whose name is taken", {"project.desktop": ("project-1.desktop", LAUNCHER)},
       launchers={"project-1.desktop"}, existing={"project.desktop": "an earlier download\n"})
expect("a launcher named only .desktop", {".desktop": (".desktop", LAUNCHER)}, launchers={".desktop"})
expect("a launcher left staged by an interrupted run", {}, launchers={"backup.desktop"},
       staged={"backup.desktop": ("backup.desktop", LAUNCHER)})
expect("a launcher among other files",
       {"photo.jpg": ("photo.jpg", "jpg"), "build.desktop": ("build.desktop", LAUNCHER),
        "report.pdf": ("report.pdf", "pdf")}, launchers={"build.desktop"})

for failure in failures:
    print(failure, file=sys.stderr)
print(f"{scenarios - len(failures)}/{scenarios} scenarios passed")
sys.exit(1 if failures else 0)
