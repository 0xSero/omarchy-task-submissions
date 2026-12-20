import json
import os
import stat
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


MAIN = b'[Desktop Entry]\nType=Application\nName=Slack\n'
OLD = MAIN + b'Exec=omarchy-launch-slack %U\n'
PERSONAL = MAIN + b'Exec=slack --profile "Design Studio" %U\n'


def put(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def snapshot(root):
    result = {}
    for path in root.rglob('*'):
        key = str(path.relative_to(root))
        if path.is_symlink():
            result[key] = ('link', os.readlink(path))
        elif path.is_file():
            info = path.stat()
            result[key] = (path.read_bytes(), info.st_ino, info.st_mtime_ns, info.st_mode)
        else:
            result[key] = ('dir',)
    return result


class Home:
    def __init__(self, root):
        self.root = root
        self.file = root / '.local/share/applications/slack.desktop'
        self.saved = self.file.with_suffix('.desktop.before-omarchy')
        self.state = root / '.local/state/omarchy/slack'
        self.marker = self.state / 'refresh-pending'
        self.reject = root / 'refuse-index'
        self.log = root / 'index.events'

    def seed(self, data=OLD):
        put(self.file, data)
        put(self.state / 'enabled', b'')
        put(self.state / 'theme.json', b'{"accent":"violet"}')

    def run(self, status=0):
        run = subprocess.run(['bash', '/app/retire.sh', self.root], cwd=self.root,
                             capture_output=True, timeout=5)
        assert run.returncode == status, (status, run.returncode, run.stderr[:160])

    def reads(self):
        return [json.loads(row) for row in self.log.read_text().splitlines()] if self.log.exists() else []

    def quiet(self, status=0):
        before = snapshot(self.root)
        self.run(status)
        assert snapshot(self.root) == before, 'unexpected edits or repeated index refresh'


@contextmanager
def home():
    with TemporaryDirectory(prefix='desktop files ') as folder:
        yield Home(Path(folder))


with home() as h:
    h.quiet()
    put(h.saved, PERSONAL)
    h.quiet()

for managed in (OLD, b'  [Desktop Entry] \r\n Type = Application\r\n Exec = "/usr/bin/omarchy-launch-slack" %U\r\n',
                MAIN + b'Exec="omarchy-launch-slack"\n[Desktop Action Other]\nExec=slack\n'):
    with home() as h:
        h.seed(managed)
        put(h.saved, PERSONAL)
        h.saved.chmod(0o640)
        h.run()
        assert h.file.read_bytes() == PERSONAL and not h.saved.exists()
        assert stat.S_IMODE(h.file.stat().st_mode) == 0o640
        assert h.reads() == [[PERSONAL.decode(), True]]
        assert not h.state.exists()
        h.quiet()

for custom in (PERSONAL + b'[Desktop Action Old]\nExec=omarchy-launch-slack %U\n',
               PERSONAL + b'# Exec=omarchy-launch-slack\n',
               MAIN + b'Exec=omarchy-launch-slack-extra %U\n',
               MAIN + b'Exec=slack --arg omarchy-launch-slack\n',
               MAIN + b'Exec[en]=omarchy-launch-slack\n',
               MAIN + b'Exec="omarchy-launch-slack\n',
               OLD + b'Exec=slack\n', OLD + b'[Desktop Entry]\nName=Other\n',
               OLD + b'Hidden=true\n', OLD + b'Type=Application\n',
               OLD.replace(b'Application', b'Link'), OLD + b'\xff'):
    with home() as h:
        h.seed(custom)
        put(h.saved, PERSONAL)
        put(h.state / 'keep', b'notes')
        before = snapshot(h.file.parent)
        h.run()
        assert snapshot(h.file.parent) == before and not h.reads(), custom
        assert list(h.state.iterdir()) == [h.state / 'keep']
        h.quiet()

with home() as h:
    h.seed()
    target = h.file.with_name('my choice.desktop')
    put(target, PERSONAL)
    h.saved.symlink_to(target.name)
    h.run()
    assert h.file.is_symlink() and os.readlink(h.file) == target.name
    assert target.read_bytes() == PERSONAL and not h.saved.is_symlink()
    assert h.reads() == [[PERSONAL.decode(), True]]
    h.quiet()

with home() as h:
    target = h.file.with_name('managed elsewhere')
    put(target, OLD)
    h.file.symlink_to(target.name)
    h.quiet()

for broken in ('directory', 'dangling'):
    with home() as h:
        h.seed()
        if broken == 'directory':
            h.saved.mkdir()
        else:
            h.saved.symlink_to('missing.desktop')
        h.quiet(2)

for backup in (False, True):
    with home() as h:
        h.seed()
        if backup:
            put(h.saved, PERSONAL)
        kept = snapshot(h.state)
        h.reject.touch()
        h.run(75)
        assert h.marker.is_file() and not h.saved.exists()
        assert all(snapshot(h.state)[k] == v for k, v in kept.items())
        if not backup:
            assert not h.file.exists()
        expected = PERSONAL.decode() if backup else None
        assert h.reads() == [[expected, False]]
        h.run(75)
        assert h.marker.exists()
        edited = MAIN + b'Exec=slack --new-preference %U\n'
        put(h.file, edited)
        before = snapshot(h.file.parent)
        h.reject.unlink()
        h.run()
        assert h.reads() == [[expected, False], [expected, False], [edited.decode(), True]]
        assert snapshot(h.file.parent) == before and not h.state.exists()
        h.quiet()
