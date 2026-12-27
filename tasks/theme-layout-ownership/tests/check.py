"""Check committed directory contents after each handoff between the two pickers."""

import runpy
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

APP = Path("/app")
sys.path.insert(0, str(APP))
import desktop


def snapshot(folder):
    if not folder.exists():
        return None
    if not folder.is_dir():
        raise AssertionError(f"not a directory: {folder}")
    return {item.relative_to(folder).as_posix(): None if item.is_dir() else item.read_bytes()
            for item in folder.rglob("*")}


def seed(folder, entries):
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in entries.items():
        path = folder / name
        if data is None:
            path.mkdir(parents=True, exist_ok=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)


def default(mode):
    return f'o.workspace_mode({{ default = "{mode}" }})\n'.encode()


def slot(number, mode):
    return f'o.workspace_mode({{ workspace = "{number}", mode = "{mode}" }})\n'.encode()


D, F, S = "dwindle", "floating", "scrolling"
EXTRA = {"notes": None, "notes/picker.bin": b"\x00\xffraw", ".local": b"keep"}
ORIGINAL = {
    **EXTRA, "default.lua": default(S) + b"-- my defaults\r\n",
    "12.lua": slot(12, F) + b"-- editor\n", "3.lua": slot(3, D)
}


class Picking(unittest.TestCase):
    def start(self, files, *, separate=True):
        tmp = tempfile.TemporaryDirectory(prefix="layout test ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.home = self.root / "user home"
        normal = self.home / ".local/state"
        alternate = self.root / "my state"
        self.state = alternate if separate else normal
        self.live = self.state / "omarchy/workspace-layouts"
        self.base = normal / "omarchy"
        self.request = self.base / "current/theme/unpacked/layout"
        self.request.parent.mkdir(parents=True)
        self.saved = self.base / "theme-layout"
        self.own = self.saved / "own"
        if files is not None:
            seed(self.live, files)
        if separate:
            seed(self.base / "workspace-layouts", {"13.lua": b"unrelated"})
            seed(alternate / "omarchy/current/theme/unpacked", {"layout": b"floating"})
        seed(self.base / "current", {"theme.name": b"Ocean"})
        seed(self.state / "omarchy", {"workspace-layout-notification": b"94"})

    def outside(self):
        return {p.relative_to(self.root): p.read_bytes() for p in self.root.rglob("*")
                if p.is_file() and self.live not in p.parents and self.saved not in p.parents}

    def invoke(self, method, *args, apply=None):
        guard = self.outside()
        calls = []
        original = desktop.apply

        def record(folder, mode, busy):
            calls.append((Path(folder).resolve(), mode, set(busy)))
            original(folder, mode, busy)

        with patch.object(desktop, "apply", record):
            module = runpy.run_path(str(APP / "layouts.py"))
            module[method](self.home, self.state, *args)
        self.assertEqual(self.outside(), guard, "unrelated data or input changed")
        self.assertEqual(calls, [] if apply is None else [(self.live.resolve(), *apply)])

    def switch(self, request, busy=(), *, apply=None):
        if request is None:
            self.request.unlink(missing_ok=True)
        else:
            self.request.write_text(request)
        self.invoke("theme", set(busy), apply=None if not apply else (apply, set(busy)))

    def check(self, live, applied=None, own=None):
        self.assertEqual(snapshot(self.live), live, "live layout tree")
        if applied is None:
            self.assertFalse(self.saved.exists(), "left a stale theme override")
        else:
            self.assertEqual((self.saved / "applied").read_text().splitlines(), [applied])
            self.assertEqual(snapshot(self.own), own, "saved user layout tree")
            self.assertEqual({p.name for p in self.saved.iterdir()},
                             {"applied"} if own is None else {"applied", "own"})

    def test_two_themes_and_an_explicit_choice(self):
        self.start(ORIGINAL)
        self.switch(" floating\n", [1, 12], apply=F)
        first = {**EXTRA, "default.lua": default(F), "1.lua": slot(1, S),
                 "12.lua": ORIGINAL["12.lua"]}
        self.check(first, F, ORIGINAL)
        self.invoke("choose", 25, S)
        pinned = {**ORIGINAL, "25.lua": slot(25, S)}
        self.check({**first, "25.lua": slot(25, S)}, F, pinned)
        self.switch("tiling\n", [4], apply=D)
        second = {**EXTRA, "default.lua": default(D), "4.lua": slot(4, F)}
        self.check(second, D, pinned)
        self.switch("dwindle", [12])
        self.check(second, D, pinned)
        self.switch(None, [4, 25])
        self.check(pinned)
        self.switch("  \n")
        self.check(pinned)

    def test_follow_live_default_even_when_saved_default_differs(self):
        self.start(ORIGINAL, separate=False)
        self.switch(F, [3, 29], apply=F)
        self.invoke("choose", 3, F)
        self.invoke("choose", 12, F)  # Already absent from live, still saved.
        self.invoke("choose", 29, S)  # Busy slot already shows S. User wants it kept.
        kept = {**EXTRA, "default.lua": ORIGINAL["default.lua"], "29.lua": slot(29, S)}
        self.check({**EXTRA, "default.lua": default(F), "29.lua": slot(29, S)}, F, kept)
        self.switch(" \n")
        self.check(kept)
        self.invoke("choose", 29, S)
        self.check({**EXTRA, "default.lua": ORIGINAL["default.lua"]})

    def test_backup_disappears_just_before_clear(self):
        self.start({"2.lua": slot(2, S)}, separate=False)
        self.switch(F, apply=F)
        seed(self.live, {"5.lua": slot(5, D) + b"-- still in use\n"})
        shutil.rmtree(self.own)
        self.switch(None)
        self.check({"default.lua": default(F), "5.lua": slot(5, D) + b"-- still in use\n"})

    def test_lost_copy_during_switch_and_clear(self):
        self.start(ORIGINAL)
        self.switch(F, [3], apply=F)
        shutil.rmtree(self.own)
        self.invoke("choose", 7, S)
        self.check({**EXTRA, "default.lua": default(F), "3.lua": slot(3, D),
                    "7.lua": slot(7, S)}, F)
        self.switch(S, [3, 7], apply=S)
        held = {**EXTRA, "default.lua": default(S), "3.lua": slot(3, D),
                "7.lua": slot(7, S), "5.lua": b"-- held by a busy workspace\n"}
        seed(self.live, {"5.lua": held["5.lua"]})
        self.check(held, S)
        self.switch(None)
        self.check(held)
        self.switch(D, apply=D)
        self.switch(None)
        self.check(held)

    def test_empty_copy_is_a_valid_restore(self):
        self.start(None)
        self.switch(F, [31], apply=F)
        self.check({"default.lua": default(F), "31.lua": slot(31, D)}, F, {})
        self.switch(None)
        self.check({})

    def test_new_user_default_replaces_the_whole_copy(self):
        self.start(ORIGINAL)
        self.switch(F, [1], apply=F)
        changed = {**EXTRA, "default.lua": default(D), "1.lua": slot(1, S),
                   "9.lua": slot(9, F)}
        seed(self.live, changed)
        self.switch(F, [18])
        self.check(changed, F, ORIGINAL)
        self.switch(S, [11], apply=S)
        self.check({**EXTRA, "default.lua": default(S), "11.lua": slot(11, D)}, S, changed)
        self.switch(None)
        self.check(changed)

    def test_user_changes_default_immediately_before_removal(self):
        self.start(ORIGINAL)
        self.switch(F, [2], apply=F)
        (self.live / "default.lua").unlink()
        self.switch(None)
        self.check({**EXTRA, "2.lua": slot(2, S)})

    def test_without_a_theme(self):
        self.start({"44.lua": slot(44, F)})
        self.switch(None, [1])
        self.check({"44.lua": slot(44, F)})
        self.invoke("choose", 44, D)
        self.check({})
        self.invoke("choose", 123, S)
        self.check({"123.lua": slot(123, S)})

    def test_first_theme_matches_existing_default(self):
        self.start(ORIGINAL)
        self.switch(S, apply=S)
        self.check({**EXTRA, "default.lua": default(S)}, S, ORIGINAL)
        self.switch(None)
        self.check(ORIGINAL)


if __name__ == "__main__":
    unittest.main()
