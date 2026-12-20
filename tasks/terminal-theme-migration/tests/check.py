import json
import os
import stat
import subprocess
import sys
import tempfile
import tomllib
from pathlib import Path


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def stamp(path):
    info = path.stat()
    return info.st_ino, info.st_mtime_ns, path.read_bytes()


class Home:
    def __init__(self, root):
        self.root = root
        self.codex = root / '.codex/config.toml'
        self.pi = root / '.pi/agent/settings.json'
        self.generated = self.pi.parent / 'themes/omarchy-system.json'
        self.old = self.pi.parent / 'extensions/omarchy-system-theme.ts'
        self.state = root / '.local/state/omarchy'
        self.palette = self.state / 'current/theme/pi.json'
        self.marks = self.state / 'activated'

    def run(self, action='activate', failed=None):
        result = subprocess.run(
            [sys.executable, '-B', '/app/themes.py', action],
            cwd=self.root, env={'HOME': str(self.root), 'PATH': os.defpath},
            capture_output=True, text=True, timeout=4,
        )
        assert result.returncode == 0, (action, result.stderr)
        if failed:
            assert failed in result.stderr.lower(), (failed, result.stderr)
            assert not (self.marks / failed).exists(), 'failed activation marked complete'

    def selected(self, tool):
        assert (self.marks / tool).is_file(), f'{tool} not marked'
        if tool == 'codex':
            assert tomllib.loads(self.codex.read_text())['tui']['theme'] == 'ansi'
        else:
            assert json.loads(self.pi.read_bytes())['theme'] == 'omarchy-system'
            assert self.generated.read_bytes() == self.palette.read_bytes()
            assert not self.old.exists()


def dotfiles(h):
    source = b'''# hand tuned
banner = """
[tui]
theme = "midnight"
"""
[profiles.work.tui]
theme = "midnight"
[ tui ] # terminal
theme = 'midnight'  # this stays
notices = ["a", "b"]
[editor]
theme = "midnight"
'''
    original = {'theme': 'paper', 'editor': {'theme': 'azure'}, 'history': [1, 2]}
    pi = json.dumps(original).encode()
    put(h.palette, b'{ "accent": "iris" }\n')
    put(h.old, b'obsolete')
    sibling = h.old.with_name('my-theme.ts')
    put(sibling, b'custom')
    targets = []
    for path, data in [(h.codex, source), (h.pi, pi), (h.generated, b'{}')]:
        target = h.root / 'dot files' / path.name
        put(target, data)
        target.chmod(0o640)
        path.parent.mkdir(parents=True, exist_ok=True)
        link = os.path.relpath(target, path.parent)
        path.symlink_to(link)
        targets.append((path, target, link, data))
    readers = [target.open('rb') for _, target, _, _ in targets]
    h.run()
    for tool in ('pi', 'codex'):
        h.selected(tool)
    for (path, target, link, data), reader in zip(targets, readers):
        with reader:
            assert reader.read() == data, f'in-place write to {target.name}'
        assert path.is_symlink() and os.readlink(path) == link
        assert stat.S_IMODE(target.stat().st_mode) == 0o640
    assert sibling.read_bytes() == b'custom'
    assert json.loads(h.pi.read_bytes()) == original | {'theme': 'omarchy-system'}
    doc = tomllib.loads(source.decode())
    doc['tui']['theme'] = 'ansi'
    assert tomllib.loads(h.codex.read_text()) == doc
    text = h.codex.read_bytes()
    assert b'# this stays' in text
    for line in source.splitlines(keepends=True):
        if b'this stays' not in line:
            assert text.count(line) == source.count(line), line
    assert set((h.root / 'dot files').iterdir()) == {entry[1] for entry in targets}
    before = [stamp(f) for f in (h.codex, h.pi, h.generated)]
    h.run()
    h.run('refresh')
    assert before == [stamp(f) for f in (h.codex, h.pi, h.generated)]
    put(h.codex, b'tui.theme = "custom"\n')
    put(h.pi, b'{"theme":"custom"}')
    put(h.palette, b'{"accent":"sun"}')
    chosen = stamp(h.codex), stamp(h.pi)
    h.run('refresh')
    assert h.generated.read_bytes() == h.palette.read_bytes()
    h.run()
    assert chosen == (stamp(h.codex), stamp(h.pi))
    h.codex.unlink()
    h.run()
    assert not h.codex.exists(), 'recreated a removed choice'


def retry(h):
    put(h.codex, b'[broken')
    put(h.pi, b'  \n')
    put(h.palette, b'{"accent":"sky"}')
    put(h.old, b'obsolete')
    bad = stamp(h.codex)
    h.run(failed='codex')
    h.selected('pi')
    assert stamp(h.codex) == bad
    put(h.pi, b'{"theme":"new"}')
    put(h.codex, b'tui . theme = "old # style" # keep\ntui.help = true\n')
    h.run()
    h.selected('codex')
    assert b'# keep' in h.codex.read_bytes()
    assert tomllib.loads(h.codex.read_text())['tui']['help'] is True
    assert json.loads(h.pi.read_bytes())['theme'] == 'new'


def bad_palette(h):
    h.codex.parent.mkdir(parents=True)
    put(h.pi, b'{"keep":true}')
    put(h.generated, b'{"ok":true}')
    put(h.old, b'legacy')
    protected = [h.generated, h.pi, h.old]
    before = list(map(stamp, protected))
    for payload in [None, b'not json', b'[]']:
        if payload is not None:
            put(h.palette, payload)
        h.run(failed='pi')
        h.selected('codex')
        assert list(map(stamp, protected)) == before
    put(h.palette, b'{}')
    put(h.pi, b'[]')
    h.run(failed='pi')
    assert h.pi.read_bytes() == b'[]' and h.old.exists()
    h.pi.unlink()
    h.run()
    h.selected('pi')


def absent(h):
    h.root.mkdir()
    h.run()
    h.run('refresh')
    assert not h.codex.parent.exists() and not h.pi.parent.exists()
    assert not h.marks.exists() or not list(h.marks.iterdir())
    put(h.palette, b'{"light":true}')
    put(h.old, b'old')
    h.run('refresh')
    assert h.generated.read_bytes() == h.palette.read_bytes()
    assert h.old.exists() and not h.pi.exists() and not (h.marks / 'pi').exists()
    h.pi.symlink_to('missing.json')
    h.run(failed='pi')
    assert h.pi.is_symlink() and not h.pi.exists() and h.old.exists()
    h.pi.unlink()
    h.run()
    h.selected('pi')
    assert not h.codex.parent.exists()


with tempfile.TemporaryDirectory() as tmp:
    for case in (dotfiles, retry, bad_palette, absent):
        case(Home(Path(tmp) / ('demo ' + case.__name__)))
    for i, raw in enumerate([b'\n', b'tui.help=true\n[profile]\ntheme="desk"',
                             b'[tui]\nhelp = true', b'[tui]', b'[other]\ntheme="night"\n',
                             b'[tui]\ntheme="ansi"\n']):
        h = Home(Path(tmp) / f'toml {i}')
        put(h.codex, raw)
        before = stamp(h.codex)
        expected = tomllib.loads(raw.decode())
        already = expected.setdefault('tui', {}).get('theme') == 'ansi'
        expected['tui']['theme'] = 'ansi'
        h.run()
        h.selected('codex')
        assert tomllib.loads(h.codex.read_text()) == expected
        if already:
            assert before == stamp(h.codex)
    for i, invalid in enumerate([b'tui=false', b'tui.theme=7']):
        h = Home(Path(tmp) / f'invalid {i}')
        put(h.codex, invalid)
        h.run(failed='codex')
        assert h.codex.read_bytes() == invalid
