"""Public behavior of the sidebar on a real, disposable filesystem."""

import errno
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

APP = Path("/app")
sys.path.insert(0, str(APP))
from folio import Folio

BEFORE = b"file:///Docs Blue\n"
AFTER = b"file:///Docs Gold\n"
WINNER = b'[ { "uri": "file:///Today", "label": "Picked at launch" } ]\n'


def identity(path):
    return path.stat().st_ino, path.read_bytes()


# The early launch case alone admits "if absent: replace". In one more
# replay, let the other process win at the filesystem call itself, after
# even an existence test inside the callback. Observe only this test's
# publication while armed. No source inspection or wall-clock delays.
at_boundary = None


def on_commit(event, args):
    global at_boundary
    if at_boundary is None or event not in ("os.rename", "os.link"):
        return
    output, claim = at_boundary
    if Path(os.fsdecode(args[1])).name == output.name:
        at_boundary = None
        claim()


sys.addaudithook(on_commit)


class Trial(Folio):
    def __init__(self, case, version, windows, edit, race):
        super().__init__(version, windows)
        self.case = case
        self.edit, self.race = edit, race
        self.events = []
        self.candidate = None
        self.winner = None

    def preview(self, stage):
        c = self.case
        self.events.append("preview")
        c.assertEqual(stage.parent, c.dst.parent)
        c.assertFalse(os.path.lexists(c.dst))
        self.candidate = identity(stage)
        self.items = json.loads(stage.read_text(encoding="utf-8"))
        if self.edit == "vanish":
            c.src.unlink()
        elif self.edit:
            s = c.src.stat()
            c.src.write_bytes(AFTER)
            os.utime(c.src, ns=(s.st_atime_ns, s.st_mtime_ns))
            if self.edit == "both":
                c.dst.write_bytes(WINNER)

    def publish(self, stage, output, install):
        c = self.case
        self.events.append("publish")
        c.assertEqual(output, c.dst)
        c.assertEqual(identity(stage), self.candidate)
        c.assertFalse(os.path.lexists(output))
        if self.race == "io":
            raise OSError(errno.EIO, "disk unavailable")

        def claim():
            # Another process claims the final name after the install request
            # and before the filesystem operation, without sleeps or polling.
            actor = ("import os,sys; os.symlink('later.json',sys.argv[1])"
                     if self.race == "link" else
                     "import sys; open(sys.argv[1], 'xb').write(sys.stdin.buffer.read())")
            subprocess.run([sys.executable, "-I", "-B", "-c", actor, str(output)],
                           input=WINNER, check=True, timeout=5)
            self.winner = output.lstat().st_ino

        global at_boundary
        if self.race in ("file", "link", "lost-ack"):
            claim()
            if self.race == "lost-ack":
                raise OSError(errno.EIO, "launch owns name")
        if self.race == "boundary":
            at_boundary = output, claim
        try:
            install(stage, output)
        finally:
            at_boundary = None
        if self.winner is None:
            c.assertEqual(identity(output), self.candidate)


class Sidebar(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="desk test ")
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.default = self.home / ".config"
        self.root = self.home / "工作 files"
        self.paths(self.root)
        self.src.parent.mkdir(parents=True)
        self.src.write_bytes(BEFORE)
        self.decoy = self.default / "gtk-3.0" / "bookmarks"
        self.decoy.parent.mkdir(parents=True)
        self.decoy.write_bytes(b"file:///Elsewhere\n")

    def paths(self, root):
        self.src = root / "gtk-3.0" / "bookmarks"
        self.dst = root / "folio" / "bookmarks.json"

    def attempt(self, code=0, *, version="json", windows=(), live="0",
                edit=None, race=None, events=("preview", "publish"), xdg="custom"):
        app = Trial(self, version, windows, edit, race)
        env = {"HOME": str(self.home), "OMARCHY_UPGRADE_TO_QUATTRO_LIVE": live}
        if xdg is not None:
            env["XDG_CONFIG_HOME"] = str(self.root) if xdg else ""
        before = {p: identity(p) for p in self.home.rglob("*")
                  if p.is_file() and not p.is_symlink() and p != self.dst}
        links = {p: p.readlink() for p in self.home.rglob("*") if p.is_symlink()}
        with patch.dict(os.environ, env, clear=True):
            migrate = runpy.run_path(str(APP / "migrate.py"))["migrate"]
            self.assertEqual(migrate(app), code)
        self.assertEqual(app.events, list(events))
        if edit == "vanish":
            del before[self.src]
        elif edit:
            before[self.src] = (before[self.src][0], AFTER)
        for path, data in before.items():
            self.assertEqual(identity(path), data)
        for path, link in links.items():
            self.assertEqual(path.readlink(), link)
        extra = {p for p in self.home.rglob("*")
                 if not p.is_dir() and p not in before and p not in links and p != self.dst}
        self.assertFalse(extra)
        if app.winner is not None:
            self.assertEqual(self.dst.lstat().st_ino, app.winner)
        if events == ("preview", "publish") and race is None:
            self.assertEqual(identity(self.dst), app.candidate)
            self.assertEqual(json.loads(self.dst.read_bytes()), app.items)

    def test_local_pin_grammar_and_first_spelling(self):
        self.src.write_bytes((
            " \tfile:///A//B/   Café  中  \"one\"  \r\nfile:///A/B ignored\r\n"
            "file:///A%20B/%23%25  x\t y \nfile:///A%2FB\nfile:///A%2fB\n"
            "file:///résumé\nfile:///r%C3%A9sum%C3%A9\nfile:/// Root\n"
            "file://// Also root\nfile:///AAAA\tB BAD\nfile:///A#B\nfile:///A?B\n"
            "file:///one%\nfile:///A%3X\nfile:///A%0\nfile:///A%９８\n"
            "file:///A\x7fZ\nfile:///A\x01Z\nfile://other/Books\n"
            "file:/tmp\nPlain text\nfile:///NoLabel  \r\n").encode("utf-8"))
        self.attempt(live="1", windows=("json", "json"))
        wanted = [("file:///A//B/", 'Café  中  "one"'), ("file:///A%20B/%23%25", "x\t y"),
                  ("file:///A%2FB", ""), ("file:///A%2fB", ""), ("file:///résumé", ""),
                  ("file:///r%C3%A9sum%C3%A9", ""), ("file:///", "Root"),
                  ("file:///NoLabel", "")]
        self.assertEqual(json.loads(self.dst.read_bytes()),
                         [{"uri": u, "label": s} for u, s in wanted])
        self.assertFalse((self.default / "folio").exists())

    def test_installation_and_late_edit(self):
        self.attempt(version=None, events=())
        self.attempt(75, version="gtk", events=())
        self.attempt(version="gtk", live="1", events=())
        self.attempt(windows=("json", "gtk"), events=())
        self.assertFalse(self.dst.parent.exists())
        self.src.write_bytes(AFTER)
        self.attempt()
        self.assertEqual(json.loads(self.dst.read_bytes()), [{"uri": "file:///Docs", "label": "Gold"}])
        self.src.write_bytes(BEFORE)
        kept = identity(self.dst)
        self.attempt(events=())
        self.attempt(version="gtk", events=())
        self.assertEqual(identity(self.dst), kept)

    def test_preview_changes(self):
        self.attempt(75, edit="rewrite", events=("preview",))
        self.assertFalse(os.path.lexists(self.dst))
        self.attempt(75, edit="vanish", events=("preview",))
        self.assertFalse(os.path.lexists(self.dst))
        self.attempt(version="gtk", events=())
        self.src.write_bytes(BEFORE)
        self.attempt(edit="both", events=("preview",))
        self.assertEqual(self.dst.read_bytes(), WINNER)

    def test_real_first_launch(self):
        for race in ("file", "lost-ack", "link", "boundary"):
            with self.subTest(race=race):
                self.attempt(race=race)
                self.attempt(version="gtk", events=())
                if race == "link":
                    self.assertEqual(self.dst.readlink(), Path("later.json"))
                else:
                    self.assertEqual(self.dst.read_bytes(), WINNER)
                self.dst.unlink()

    def test_failure_then_retry(self):
        self.dst.parent.mkdir()
        self.dst.with_suffix(".tmp").write_bytes(b"unrelated")
        self.src.write_bytes(b"bad line\nfile:///Bad%X\n")
        self.attempt(1, race="io")
        self.assertFalse(os.path.lexists(self.dst))
        self.attempt()
        self.assertEqual(json.loads(self.dst.read_bytes()), [])

    def test_default_root(self):
        self.paths(self.default)
        for xdg in ("", None):
            self.attempt(xdg=xdg)
            self.assertEqual(json.loads(self.dst.read_bytes()),
                             [{"uri": "file:///Elsewhere", "label": ""}])
            self.dst.unlink()
        self.assertFalse((self.root / "folio").exists())


if __name__ == "__main__":
    unittest.main()
