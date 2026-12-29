"""Behavioral checks. All homes, links and desktop events are synthetic."""
import os
import stat
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path

sys.path.insert(0, "/app")
import overrides


def paths(home):
    return (home / ".config/omarchy/shell.toml",
            home / ".config/alacritty/alacritty.toml")


def put(path, source):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(source.encode("utf-8"))


def raw(path):
    return path.read_bytes().decode("utf-8") if path.exists() else None


def settings(home):
    def font(path):
        return tomllib.loads(raw(path) or "").get("font", {})

    shell, terminal = paths(home)
    return (font(shell).get("base-size", 12),
            font(terminal).get("size", 9) if terminal.exists() else None)


def snapshot(home):
    return {p.relative_to(home): (p.read_bytes(), stat.S_IMODE(p.stat().st_mode),
                                  os.readlink(p) if p.is_symlink() else None)
            for p in home.rglob("*") if p.is_file()}


class Dotfiles(unittest.TestCase):
    def home(self, shell=None, terminal=None):
        root = tempfile.TemporaryDirectory(prefix="desk 台 ")
        self.addCleanup(root.cleanup)
        home = Path(root.name)
        for path, source in zip(paths(home), (shell, terminal)):
            if source is not None:
                put(path, source)
        return home

    def status(self, home, expected):
        before = snapshot(home)
        self.assertEqual(settings(home), expected)
        self.assertEqual(overrides.current(home), expected)
        self.assertEqual(snapshot(home), before, "status changed the files")

    def change(self, home, px, points, factor, terminal_pt):
        events = []
        expected = (px if px is not None else 12, terminal_pt)
        overrides.apply(home, px, points, lambda value: events.append((value, settings(home))))
        self.assertEqual(events, [(factor, expected)], "both files must be ready at notification")
        self.status(home, expected)

    def test_adjacent_comment(self):
        home = self.home("[font]# large\nbase-size = 14\n")
        self.status(home, (14, None))
        self.change(home, 16, 11, "1.3636", None)
        self.assertEqual(raw(paths(home)[0]), "[font]# large\nbase-size = 16\n")
        self.change(home, None, 11, None, None)
        self.assertEqual(raw(paths(home)[0]), "[font]# large\n")
        self.assertFalse(paths(home)[1].exists())

    def test_in_place(self):
        for header, nl in [("[font]", "\n"), (" [ font ]# 14px", "\r\n"),
                           ("\t[font ]  # wide", "\n"), ("[font]#字", "\r\n")]:
            with self.subTest(header=header):
                shell = nl.join([
                    '# [font]', 'memo = """', '[font]', 'base-size = 14', '"""',
                    header, 'name = "Desk #2"', '  base-size\t= @px@  # desk',
                    'notes = """', '[other]', 'base-size = 14', '"""',
                    '[font.normal]', 'base-size = 32', '[bar]', 'base-size = 19',
                ])
                terminal = nl.join([
                    'size = 98', '[window]', 'size = 12', header,
                    '  size = @pt@# points', '[font.bold]', 'size = 99', '',
                ])
                home = self.home(shell.replace("@px@", "14"), terminal.replace("@pt@", "10.5"))
                self.status(home, (14, 10.5))
                for px, gtk, factor, pt in [
                    (14, 11, "1.1818", 11), (18, 11, "1.5455", 14),
                    (9, 10, "0.8000", 7), (20, 12, "1.6667", 15),
                    (None, 11, None, 9), (None, 11, None, 9)
                ]:
                    self.change(home, px, gtk, factor, pt)
                    expected = (shell.replace("@px@", str(px)) if px else
                                shell.replace("  base-size\t= @px@  # desk" + nl, ""))
                    self.assertEqual(raw(paths(home)[0]), expected)
                    term = raw(paths(home)[1])
                    left, right = terminal.split("@pt@")
                    self.assertTrue(term.startswith(left) and term.endswith(right))
                    self.assertEqual(float(term[len(left):-len(right)]), pt)

    def preserved(self, path, before, key, value):
        edited = raw(path)
        doc = tomllib.loads(before)
        doc.setdefault("font", {})[key] = value
        self.assertEqual(tomllib.loads(edited), doc)
        if "\r\n" in before:
            self.assertNotIn("\n", edited.replace("\r\n", ""))
        else:
            self.assertNotIn("\r", edited)
        # Allow either insertion point in an existing table. No line may
        # migrate, be normalized or vanish in exchange for a new setting.
        rows = iter(edited.splitlines())
        for original in before.splitlines():
            self.assertIn(original, rows)

    def test_insert(self):
        documents = [
            "", "# desk\n", "[font]# last", "[ font ]\nfamily = 'Mono'\n[bar]\nx = 1",
            "[font.normal]\r\nfamily = 'Mono'\r\n",
            "msg = '''\n[font]\nbase-size = 8\nsize = 22\n'''\n[font]# real\n",
            'note = """\n[font]\n"""\n[other]\nfamily = "extra"\n',
            '[font]\r\nnotes = """\r\n[font]\r\n"""\r\n[footer]\r\nsize = 21\r\n',
        ]
        for index, source in enumerate(documents):
            with self.subTest(index=index):
                home = self.home(source, source)
                shell, terminal = paths(home)
                self.status(home, (12, 9))
                self.change(home, 10, 15, "0.8667", 8)
                self.preserved(shell, source, "base-size", 10)
                self.preserved(terminal, source, "size", 8)
                self.change(home, 10, 15, "0.8667", 8)
                self.change(home, None, 15, None, 9)
                self.assertNotIn("base-size", tomllib.loads(raw(shell))["font"])
                self.preserved(terminal, source, "size", 9)

    def test_absent(self):
        home = self.home()
        shell, terminal = paths(home)
        self.status(home, (12, None))
        self.change(home, None, 12, None, None)
        self.assertFalse(shell.exists())
        self.change(home, 13, 12, "1.0833", None)
        self.assertFalse(terminal.exists())
        home = self.home("# leave me\n", "[font.normal]\nfamily = 'Mono'\n")
        self.change(home, None, 10, None, 9)
        self.assertEqual(raw(paths(home)[0]), "# leave me\n")

    def test_links(self):
        home = self.home()
        targets = []
        for path, row in zip(paths(home), ["base-size = 12", "size = 9"]):
            target = home / "dot files" / path.name
            put(target, "[font]# local\n" + row + "\n")
            target.chmod(0o640)
            path.parent.mkdir(parents=True)
            link = os.path.relpath(target, path.parent)
            path.symlink_to(link)
            targets.append((path, link, target))
        self.change(home, 16, 11, "1.3636", 12)
        self.change(home, None, 11, None, 9)
        for path, link, target in targets:
            self.assertEqual(os.readlink(path), link)
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o640)

    def test_invalid(self):
        valid = "[font]\nbase-size = 14\nsize = 11\n"
        duplicate = "[font]# old\nbase-size = 14\n[font]\nbase-size = 16\n"
        for shell, terminal, px in [
            (valid, valid, 8), (valid, valid, 21),
            (duplicate, valid, 16), (valid, duplicate, None),
            (valid, '[font]\nsize = "oops\n', 19), (None, "[broken", 14),
        ]:
            with self.subTest(shell=shell, terminal=terminal, px=px):
                home = self.home(shell, terminal)
                before = snapshot(home)
                events = []
                if px not in (8, 21):
                    with self.assertRaises(ValueError):
                        overrides.current(home)
                with self.assertRaises(ValueError):
                    overrides.apply(home, px, 11, events.append)
                self.assertEqual(events, [])
                self.assertEqual(snapshot(home), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
