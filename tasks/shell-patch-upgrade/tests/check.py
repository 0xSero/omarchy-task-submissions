import difflib
import gzip
import hashlib
import json
import os
import resource
import shutil
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

PATCHES = "/app/bin/omarchy-touch-patches"
TWEAKS = "/app/bin/omarchy-touch-tweaks"
ORDERS = ((TWEAKS, PATCHES), (PATCHES, TWEAKS))
SHARE = "usr/share/omarchy/"
ABOUT = "usr/bin/omarchy-launch-about"
NIGHT = SHARE + "shell/Night Light.qml"

# The package, as {path in the root: text}. The menu is large so that a size limit can hit it alone.
MENU, TOAST = SHARE + "shell/Menu.qml", SHARE + "shell/Toast.qml"
PANEL, TRAY = SHARE + "shell/Panel.qml", SHARE + "shell/Tray.qml"
CREATED = SHARE + "shell/touch/Back.qml"


def lines(name, count):
    return "".join(f"{name} line {i}\n" for i in range(count))


V1 = {
    MENU: lines("menu", 400),
    TOAST: lines("toast", 40),
    PANEL: lines("panel", 30) + "gap: 4\nmid\ngap: 4\n",
    TRAY: lines("tray", 20),
    NIGHT: lines("night", 20),
    ABOUT: "#!/bin/bash\n" + lines("about", 20),
}
# Every file changes, away from all the edits below.
V2 = {path: text.replace(" line 1\n", " line one, new release\n") for path, text in V1.items()}


def swap(text, edits):
    for old, new in edits:
        assert old in text
        text = text.replace(old, new)
    return text


def patch(changes, created=None, base=V1):
    """A patch file from {path: [(old, new)]} against base, plus created files."""
    out = ""
    for path, edits in changes.items():
        rel = path.removeprefix(SHARE) if path != ABOUT else "bin/omarchy-launch-about"
        out += "".join(difflib.unified_diff(
            base[path].splitlines(True), swap(base[path], edits).splitlines(True), f"a/{rel}", f"b/{rel}"))
    for path, text in (created or {}).items():
        out += "".join(difflib.unified_diff(
            [], text.splitlines(True), "/dev/null", "b/" + path.removeprefix(SHARE)))
    return out


def tweak(path, edits):
    rel = path.removeprefix(SHARE) if path != ABOUT else "bin/omarchy-launch-about"
    return json.dumps({"file": rel, "edits": [
        {"find": old, "replace": new, "count": count} for old, new, count in edits]})


BACK = [("menu line 100\n", "menu line 100\n" + lines("back button", 200))]
SWIPE = [("toast line 20\n", "toast swipe\n")]
REPLY = [("toast line 30\n", "toast reply\n")]
NARROW = [("about line 10\n", "about narrow\n")]
TYPING = [("menu line 300\n", "menu line 300\ntyping: false\n")]
STRIP = [("gap: 4\n", "gap: 4 - keyboard\n")]
HOVER = [("tray line 10\n", "tray hover\n")]
STEP = [("night line 10\n", "night step\n")]
BACK_FILE = {CREATED: "Back {}\n"}

MODS = {
    "patches/10-back.patch": patch({MENU: BACK, TOAST: SWIPE}, BACK_FILE),
    "patches/20-reply.patch": patch({TOAST: REPLY}),
    "patches/30-narrow.patch": patch({ABOUT: NARROW}),
    "tweaks/night.json": tweak(NIGHT, [("night line 10\n", "night step\n", 1)]),
    "tweaks/panel.json": tweak(PANEL, [("gap: 4\n", "gap: 4 - strip\n", 2), ("strip", "keyboard", 2)]),
    "tweaks/tray.json": tweak(TRAY, [("tray line 10\n", "tray hover\n", 1)]),
    "tweaks/typing.json": tweak(MENU, [("menu line 300\n", "menu line 300\ntyping: false\n", 1)]),
}
EDITS = {MENU: BACK + TYPING, TOAST: SWIPE + REPLY, ABOUT: NARROW, PANEL: STRIP, TRAY: HOVER, NIGHT: STEP}


def result(package, edits=EDITS, created=BACK_FILE):
    return {path: swap(text, edits.get(path, [])) for path, text in package.items()} | created


class System:
    def __init__(self, package=V1, mods=MODS):
        self.root = Path(tempfile.mkdtemp())
        self.files = []
        self.output = ""
        for name in ("patches", "tweaks"):
            (self.root / "etc/omarchy-touch" / name).mkdir(parents=True)
        for name, text in mods.items():
            self.configure(name, text)
        self.db("omarchy-settings-9.0.0-1", {path: "another package\n" for path in V1})
        self.install(package, "4.6.0-1")

    def configure(self, name, text):
        path = self.root / "etc/omarchy-touch" / name
        path.unlink() if text is None else path.write_text(text)

    def db(self, entry, package):
        out = ["#mtree", "/set type=file uid=0 gid=0 mode=644"]
        for path, text in package.items():
            digest = hashlib.sha256(text.encode()).hexdigest()
            path = path.replace(" ", "\\040")
            out.append(f"./{path} time=1.0 size={len(text)} sha256digest={digest}")
        out.append(f"./{SHARE}bin/omarchy-launch-about time=1.0 mode=777 type=link link=/{ABOUT}")
        target = self.root / "var/lib/pacman/local" / entry / "mtree"
        target.parent.mkdir(parents=True)
        target.write_bytes(gzip.compress("\n".join(out).encode() + b"\n"))

    def put(self, path, text):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.unlink(missing_ok=True)
        target.write_text(text)
        target.chmod(0o755 if path == ABOUT else 0o644)

    def install(self, package, version):
        for path in self.files:
            (self.root / path).unlink(missing_ok=True)
        for old in (self.root / "var/lib/pacman/local").glob("omarchy-[0-9]*"):
            shutil.rmtree(old)
        for path, text in package.items():
            self.put(path, text)
        link = self.root / SHARE / "bin/omarchy-launch-about"
        link.parent.mkdir(exist_ok=True)
        if not link.is_symlink():
            link.symlink_to("/" + ABOUT)
        self.files = list(package)
        self.db(f"omarchy-{version}", package)

    def run(self, order, limit=None):
        def restrict():
            if limit:
                resource.setrlimit(resource.RLIMIT_FSIZE, (limit, limit))
        self.output = ""
        statuses = []
        for command in order:
            done = subprocess.run([command], env={**os.environ, "TOUCH_ROOT": str(self.root)},
                                  stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=30,
                                  stderr=subprocess.STDOUT, preexec_fn=restrict)
            self.output += done.stdout.decode(errors="replace")
            statuses.append(done.returncode)
        return not any(statuses)

    def texts(self):
        return {str(p.relative_to(self.root)): p.read_text()
                for p in (self.root / "usr").rglob("*") if p.is_file() and not p.is_symlink()}

    def stats(self):
        return {str(p): (p.lstat().st_ino, p.lstat().st_mtime_ns, p.lstat().st_mode)
                for p in (self.root / "usr").rglob("*") if not p.is_dir() or p.is_symlink()}

    def check(self, expected):
        found = self.texts()
        for path in sorted({*expected, *found}):
            assert found.get(path) == expected.get(path), f"{path} is wrong\n{self.output}"
        link = self.root / SHARE / "bin/omarchy-launch-about"
        assert link.is_symlink() and os.readlink(link) == "/" + ABOUT, "Replaced a link"
        for path in self.files:
            mode = (self.root / path).stat().st_mode & 0o777
            assert mode == (0o755 if path == ABOUT else 0o644), f"Mode of {path}: {mode:o}"

    def settle(self, order, expected, left_out=()):
        """Both commands give the expected files and report, and running them again writes nothing."""
        for again in (False, True, True):
            before = self.stats()
            fine = self.run(order)
            self.check(expected)
            assert fine == (not left_out), f"Wrong exit status\n{self.output}"
            for name in left_out:
                assert name in self.output, f"Didn't name {name}\n{self.output}"
            if again:
                assert self.stats() == before, "Wrote a file with nothing to do"
            order = order[::-1] if again else order

    def refuse(self, order, path):
        for _ in range(2):
            before, texts = self.stats(), self.texts()
            assert not self.run(order), f"Accepted an edit to {path}"
            assert self.texts() == texts and self.stats() == before, f"Wrote despite an edit to {path}"
            assert Path(path).name in self.output, f"Didn't name {path}\n{self.output}"


def test_install(order):
    System().settle(order, result(V1))


def test_upgrades(order):
    system = System()
    for number, package in enumerate((V1, V2, V1 | {MENU: V2[MENU]}, V2 | {MENU: V2[MENU] + "end\n"}, V1)):
        system.install(package, f"4.6.{number}-1")
        system.settle(order, result(package))


def test_upgrade_before_any_run(order):
    system = System()
    system.run(order)
    system.install(V2, "4.6.1-1")
    system.install(V1 | {TRAY: V2[TRAY]}, "4.6.2-1")
    system.settle(order, result(V1 | {TRAY: V2[TRAY]}))


def test_reinstall_one_file(order):
    for path in V1:
        system = System()
        system.run(order)
        system.put(path, V1[path])
        system.settle(order, result(V1))


def test_change_mods(order):
    system = System()
    system.settle(order, result(V1))
    # Removing the first patch removes its created file too.
    system.configure("patches/10-back.patch", None)
    edits = EDITS | {MENU: TYPING, TOAST: REPLY}
    system.settle(order, result(V1, edits, {}))
    system.configure("tweaks/panel.json", None)
    system.configure("tweaks/tray.json", tweak(TRAY, [("tray line 12\n", "tray tap\n", 1)]))
    edits |= {PANEL: [], TRAY: [("tray line 12\n", "tray tap\n")]}
    system.settle(order, result(V1, edits, {}))
    # A patch and a tweak that build on an earlier patch.
    later = V1 | {TOAST: swap(V1[TOAST], REPLY)}
    more = [("toast reply\n", "toast reply\ntoast send\n")]
    system.configure("patches/40-send.patch", patch({TOAST: more}, base=later))
    system.configure("tweaks/send.json", tweak(TOAST, [("toast send\n", "toast send now\n", 1)]))
    edits |= {TOAST: REPLY + more + [("toast send\n", "toast send now\n")]}
    system.settle(order, result(V1, edits, {}))
    for name in ("patches/20-reply.patch", "patches/30-narrow.patch", "patches/40-send.patch",
                 "tweaks/night.json", "tweaks/send.json", "tweaks/tray.json", "tweaks/typing.json"):
        system.configure(name, None)
    system.settle(order, V1)


def test_partial_patch(order):
    # The toast half of the first patch no longer fits, so its menu half and new file stay out.
    system = System()
    system.settle(order, result(V1))
    package = V2 | {TOAST: V2[TOAST].replace("toast line 20\n", "toast rewritten\n")}
    edits = EDITS | {MENU: TYPING, TOAST: REPLY}
    system.install(package, "4.6.1-1")
    system.settle(order, result(package, edits, {}), ["10-back.patch"])
    system.install(V2, "4.6.2-1")
    system.settle(order, result(V2))


def test_patch_needs_exact_context(order):
    package = V1 | {TOAST: V1[TOAST].replace("toast line 33\n", "toast context\n")}
    system = System(package)
    system.settle(order, result(package, EDITS | {TOAST: SWIPE}), ["20-reply.patch"])


def test_partial_tweak(order):
    system = System()
    system.run(order)
    for edits in ([("gap: 4\n", "gap: 5\n", 2), ("absent\n", "x\n", 1)],
                  [("gap: 4\n", "gap: 5\n", 1)]):
        system.configure("tweaks/panel.json", tweak(PANEL, edits))
        system.settle(order, result(V1, EDITS | {PANEL: []}), ["panel.json"])
    system.configure("tweaks/panel.json", MODS["tweaks/panel.json"])
    system.settle(order, result(V1))


def test_foreign_edit(order):
    for path in (MENU, TOAST, PANEL, ABOUT, CREATED):
        for pending in (False, True):
            system = System()
            system.settle(order, result(V1))
            if pending:
                # The upgrade's files are in place, but the hooks haven't run yet.
                system.install(V2, "4.6.1-1")
            edited = (system.root / path).read_text() + "my own line\n"
            (system.root / path).write_text(edited)
            system.refuse(order, path)
            package = V2 if pending else V1
            if path == CREATED:
                (system.root / path).unlink()
            else:
                system.put(path, package[path])
            system.settle(order, result(package))


def test_foreign_edit_before_first_run(order):
    for path in (MENU, TRAY):
        system = System()
        (system.root / path).write_text(V1[path] + "my own line\n")
        system.refuse(order, path)


def test_foreign_edit_after_removing_mod(order):
    # The files these commands wrote stay managed until they are restored.
    for name, path in (("patches/10-back.patch", CREATED), ("tweaks/panel.json", PANEL)):
        system = System()
        system.settle(order, result(V1))
        (system.root / path).write_text("my own version\n")
        system.configure(name, None)
        system.refuse(order, path)


def test_existing_file_at_created_path(order):
    system = System()
    system.put(CREATED, "my own back button\n")
    system.refuse(order, CREATED)


def test_dropped_file(order):
    system = System()
    system.settle(order, result(V1))
    package = {path: text for path, text in V2.items() if path not in (TRAY, TOAST)}
    system.install(package, "4.7.0-1")
    edits = EDITS | {MENU: TYPING}
    system.settle(order, result(package, edits, {}), ["10-back.patch", "20-reply.patch", "tray.json"])
    for name in ("patches/10-back.patch", "patches/20-reply.patch", "tweaks/tray.json"):
        system.configure(name, None)
    system.settle(order, result(package, edits, {}))


def test_package_ships_created_file(order):
    # The package takes over a path that our patch had created.
    system = System()
    system.settle(order, result(V1))
    package = V2 | {CREATED: "Back from the package {}\n"}
    system.install(package, "4.6.1-1")
    system.settle(order, result(package, EDITS | {MENU: TYPING, TOAST: REPLY}, {}), ["10-back.patch"])
    system.install(V2, "4.6.2-1")
    system.settle(order, result(V2))


def test_failed_write(order):
    # The patched menu fits the limit and the tweaked one doesn't, so the last write fails.
    typing = [("menu line 300\n", "menu line 300\n" + lines("typing", 1000))]
    old, new = typing[0]
    mods = MODS | {"tweaks/typing.json": tweak(MENU, [(old, new, 1)])}
    everything = EDITS | {MENU: BACK + typing}
    limit = len(swap(V1[MENU], BACK)) + 1000
    for upgrade in (False, True):
        system = System(mods=mods)
        package = V1
        if upgrade:
            system.settle(order, result(V1, everything))
            system.install(V2, "4.6.1-1")
            package = V2
        assert not system.run(order, limit), "Reported success after a failed write"
        found = system.texts()
        patches = {MENU: BACK, TOAST: SWIPE + REPLY, ABOUT: NARROW}
        tweaks = {MENU: typing, PANEL: STRIP, TRAY: HOVER, NIGHT: STEP}
        for path, text in package.items():
            # A patch can also miss out when its own scratch copy can't be written.
            fewer = patches | {MENU: [], TOAST: REPLY}
            whole = {swap(text, edits.get(path, [])) for edits in ({}, patches, tweaks, everything, fewer)}
            assert found.get(path) in whole, f"{path} is neither the old nor the new file"
        assert found.get(CREATED, BACK_FILE[CREATED]) == BACK_FILE[CREATED]
        system.settle(order, result(package, everything))


failed = 0
for command in (PATCHES, TWEAKS):
    os.chmod(command, 0o755)
for name, test in list(globals().items()):
    if not name.startswith("test_"):
        continue
    for order in ORDERS:
        label = f"{name} ({Path(order[0]).name} first)"
        try:
            test(order)
            print(f"ok   {label}")
        except Exception:
            failed += 1
            print(f"FAIL {label}")
            traceback.print_exc(limit=-1, file=sys.stdout)
sys.exit(bool(failed))
