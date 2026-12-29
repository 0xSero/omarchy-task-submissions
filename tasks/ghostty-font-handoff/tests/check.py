"""Exercise the picker using only its command-line contract and real dotfiles."""

import json
import os
import random
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def snapshot(home, readonly):
    files = {}
    for path in home.rglob("*"):
        st = path.lstat()
        if path.is_symlink():
            data = (os.readlink(path), st.st_ino)
        elif path.is_file():
            data = path.read_bytes()
        else:
            data = None
        # Equal bytes alone would miss a rewrite during a query or no-op.
        stamp = (st.st_ino, st.st_mtime_ns, st.st_ctime_ns) if readonly and data is not None else None
        files[path] = (data, st.st_mode, stamp)
    return files


class Home:
    def __init__(self, root, name):
        self.root = root / name
        self.conf = self.root / "terminal files"
        self.conf.mkdir(parents=True)

    def put(self, name, text, mode=0o640):
        path = self.conf / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())
        path.chmod(mode)
        os.utime(path, (1600000000, 1600000000))

    def check(self, stack, family=None, edit=None, *, relative=False):
        """None as the expected stack means a missing required include."""
        expected = snapshot(self.root, edit is None)
        if edit:
            name, text = edit
            path = self.conf / name
            expected[path] = (text.encode(), expected[path][1], None)
        config = self.conf / "config"
        if relative:
            config = config.relative_to(self.root)
        cmd = [sys.executable, "-B", "/app/font_switch.py", str(config)]
        if family is not None:
            cmd.append(family)
        result = subprocess.run(
            cmd, cwd=self.root, check=False, capture_output=True, timeout=4,
            env={**os.environ, "HOME": str(self.root)},
        )
        case = (self.root.name, family)
        actual = snapshot(self.root, edit is None)
        assert actual.keys() == expected.keys(), (case, "changed file list")
        for path, want in expected.items():
            assert actual[path] == want, (case, "unexpected edit", path.relative_to(self.root))
        if stack is None:
            assert result.returncode > 0, (case, "missing required file")
        else:
            assert result.returncode == 0, (case, result.stderr[:300])
            assert json.loads(result.stdout.decode()) == stack, (case, stack, result.stdout[:300])


def regular(root):
    home = Home(root, "healthy")
    prefix = ('\t# config-file = missing\n  # font-family = Old\r\n\n'
              'font-family-bold = Old\nFont-Family = Ignore\n\tfont-family\t= "')
    suffix = ('" \t\r\nfont-family = Noto Sans CJK JP\nfont-family-italic=Old\n'
              'font-family=Old\nfont-family = Noto Sans CJK JP')
    tail = ["Noto Sans CJK JP", "Old", "Noto Sans CJK JP"]
    home.put("config", prefix + "Old" + suffix, 0o600)
    home.check(["Old", *tail], relative=True)
    home.check(["Old", *tail], "Old")
    new = "Mono #2, UI=日本語"
    home.check([new, *tail], new, ("config", prefix + new + suffix))
    home.check([new, *tail])


def linked(root):
    home = Home(root, "dotfiles")
    home.put("repo/entry", "config-file = profiles/live\nfont-family=Retired\n")
    (home.conf / "config").symlink_to("repo/entry")
    home.put("repo/profiles/live", "font-family = Wrong base\n")
    home.put("repo/tail", "font-family = Wrong child\n")
    home.put("profiles/tail", "font-family=源ノ角ゴシック\n")
    prefix = 'config-file=tail\nfont-family=""\nfont-family = '
    home.put("repo/live", prefix + "JetBrains Mono\t", 0o604)
    (home.conf / "profiles/live").symlink_to("../repo/live")
    home.check(["JetBrains Mono", "源ノ角ゴシック"])
    home.check(["Iosevka", "源ノ角ゴシック"], "Iosevka", ("repo/live", prefix + "Iosevka\t"))
    # An external profile edit moves the effective assignment to another file.
    home.put("profiles/tail", "font-family=\nfont-family=Live\n")
    home.check(["Live"])
    home.check(["Updated"], "Updated", ("profiles/tail", "font-family=\nfont-family=Updated\n"))


def missing(root):
    home = Home(root, "late missing include")
    home.put("config", "font-family=Ready\nconfig-file = ?extra\nconfig-file=group\n")
    home.put("group", 'config-file = "?extra"\n')
    home.check(None)
    home.check(None, "Premature")
    home.put("?extra", "font-family=Literal\n")
    home.check(["Ready", "Literal"])
    home.put("extra", "font-family=Optional\nconfig-file=required\n")
    home.check(None, "Still early")
    home.put("required", "font-family=Required\n")
    home.check(["Ready", "Optional", "Required", "Literal"])

    home.put("group", "config-file = site\n")
    home.put("config", "font-family=Ready\nconfig-file=?site\nconfig-file=group\n")
    home.check(None, "Wait for site")
    home.put("site", "font-family=Restored\n")
    home.check(["Ready", "Restored"])


def competing_resets(root):
    home = Home(root, "profiles")
    home.put("config", 'config-file=primary\nconfig-file=secondary\nfont-family="Base"\n')
    home.put("primary", "config-file=local\n")
    home.put("secondary", "font-family=\nfont-family=Backup\nconfig-file=extra\n")
    home.put("local", 'font-family=""\nfont-family="Backup"')
    home.put("extra", "font-family=Symbols\n")
    home.check(["Backup", "Symbols"])
    home.check(["Local", "Symbols"], "Local", ("local", 'font-family=""\nfont-family="Local"'))
    home.check(["Local", "Symbols"])


def append_cases(root):
    for i, (before, separator, eol) in enumerate([
        ("", "", "\n"), ("# no final newline", "\n", "\n"),
        ("config-file=style\r\n# untouched\n", "", "\r\n"),
    ]):
        home = Home(root, f"no reset {i}")
        home.put("config", before)
        home.put("style", "font-family-bold=Bold\n")
        home.check([])
        after = before + separator + 'font-family = "New Face"' + eol
        home.check(["New Face"], "New Face", ("config", after))
        home.check(["New Face"], "New Face")

    home = Home(root, "last reset")
    home.put("config", "font-family=Old\nfont-family=\nconfig-file=reset\nconfig-file=style\n")
    before = 'font-family=A\r\nfont-family = "" \n# preserve'
    home.put("repo/file", before)
    (home.conf / "reset").symlink_to("repo/file")
    home.put("style", "font-family-bold=Bold\n")
    home.check([])
    home.check(["新"], "新", ("repo/file", before + '\r\nfont-family = "新"\r\n'))
    home.check(["新"])


def generated(root, seed):
    """Write known queue levels in advance, without parsing the resulting files."""
    rng = random.Random(seed)
    home = Home(root, f"layers {seed}")
    width = rng.randrange(2, 6)
    labels = rng.sample(range(100, 999), 2 * width + 1)
    paths = ["config", *(f"set/face #{label}=x" for label in labels)]
    # Siblings each enqueue one child. The first child enqueues one final leaf.
    links = ["" for _ in paths]
    for i in range(1, width + 1):
        path = paths[i] if i % 2 else home.conf / paths[i]
        links[0] += f'config-file = "{path}"\n'
        links[i] = f"config-file = {Path(paths[width + i]).name}\n"
    links[0] += f"config-file = set/../{paths[1]}\n"
    links[width + 1] = f"config-file = {Path(paths[-1]).name}\n"
    links[-1] = "config-file=../config\n"

    owner = seed % len(paths)
    reset = owner - seed % 2
    faces = [f"字形 {label}, #3={seed}" for label in [seed, *labels]]
    faces[-1] = faces[owner]  # Also exercise duplicate names across files.
    new = f"Mono {seed} #4, weight=500"
    for i, name in enumerate(paths):
        eol = rng.choice(["\n", "\r\n"])
        quote = rng.choice(['"', ""])
        left = links[i] + ('font-family = ""\n' if i == reset == owner else "")
        left += f"\tfont-family \t=\t{quote}"
        right = quote + " \t" + eol
        if i == reset < owner:
            right += "font-family= \t" + eol
        home.put(name, left + faces[i] + right)
        if i == owner:
            edit = (name, left + new + right)
    home.check(faces[owner:], relative=True)
    home.check([new, *faces[owner + 1:]], new, edit)
    home.check([new, *faces[owner + 1:]], new)


with TemporaryDirectory() as temp:
    root = Path(temp).resolve()
    regular(root)
    linked(root)
    missing(root)
    competing_resets(root)
    append_cases(root)
    for seed in range(12):
        generated(root, seed)
print("Verified regular fonts, linked profiles, include failures, empty stacks and 12 queue variants")
