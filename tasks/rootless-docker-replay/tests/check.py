import json
import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, '/app')
from store import manifest


PLAN = {'batch': 'move', 'cursor': 41, 'volumes': {'logs': 'd3', 'cache': 'd1', 'db': 'd2'}}
NAMES = sorted(PLAN['volumes'])
FIRST = ['install:' + name for name in NAMES]


def write(root, name, value):
    (root / (name + '.json')).write_text(json.dumps(value))


def live():
    volumes = {n: {'id': v, 'owner': 'move', 'holders': ['move']}
               for n, v in PLAN['volumes'].items()}
    volumes['notes'] = {'id': 'external', 'owner': 'someone', 'holders': ['editor']}
    return {'volumes': volumes, 'started': False, 'tail': 44, 'events': [
        [40, 'db', 'attach', 'old'], [41, 'db', 'detach', 'old'],
        [42, 'db', 'attach', 'move'], [43, 'notes', 'attach', 'editor'],
        [44, 'cache', 'attach', 'move']]}


@contextmanager
def batch():
    with TemporaryDirectory(prefix='copy job ') as folder:
        root = Path(folder)
        write(root, 'plan', PLAN)
        write(root, 'live', live())
        for name in NAMES:
            src = root / 'system' / name
            dest = root / 'user' / name
            src.mkdir(parents=True)
            dest.mkdir(parents=True)
            src.chmod(0o750)
            (src / '.version').write_bytes(b'\x00\xff' + name.encode())
            (src / 'empty').mkdir(mode=0o700)
            (src / 'nested dir').mkdir()
            data = src / 'nested dir' / 'table 1'
            data.write_bytes(b'row\n' + name.encode())
            data.chmod(0o640)
            os.link(data, src / 'table again')
            (src / 'alias').symlink_to('nested dir/table 1')
            (src / 'dangling').symlink_to('missing')
            (dest / 'stale').write_bytes(b'old')
        (root / 'user/notes').mkdir()
        (root / 'user/notes/preserve').write_bytes(b'live')
        (root / 'work/db').mkdir(parents=True)
        (root / 'work/db/old').write_bytes(b'torn')
        yield root


def invoke(root, status, events):
    before = manifest(root / 'system')
    result = subprocess.run(['bash', '/app/resume.sh', root], timeout=5, capture_output=True)
    assert result.returncode == status, (result.returncode, status, result.stderr)
    assert manifest(root / 'system') == before, 'source was modified'
    assert (root / 'user/notes/preserve').read_bytes() == b'live'
    log = root / 'actions'
    assert (log.read_text().splitlines() if log.exists() else []) == events, events
    if status == 0:
        assert json.loads((root / 'receipt.json').read_text()) == PLAN
        assert not (root / 'work').exists() or not list((root / 'work').iterdir())


def intact(root):
    for name in NAMES:
        src, dst = root / 'system' / name, root / 'user' / name
        assert manifest(src) == manifest(dst), ('tree or metadata drift', name)
        for path in src.rglob('*'):
            if path.is_file() and not path.is_symlink():
                assert not path.samefile(dst / path.relative_to(src)), 'cross-store hard link'


def refuse(change):
    with batch() as root:
        state = live()
        change(state)
        write(root, 'live', state)
        before = manifest(root / 'user')
        invoke(root, 3, [])
        assert not (root / 'receipt.json').exists()
        assert before == manifest(root / 'user')


def transient(state):
    state['events'].extend([[45, 'db', 'attach', 'reader'], [46, 'db', 'detach', 'reader']])
    state['tail'] = 46


for change in (transient, lambda s: s.update(started=True),
               lambda s: s['volumes'].pop('logs'),
               lambda s: s['volumes']['logs'].update(id='replacement'),
               lambda s: s['volumes']['db'].update(owner='other'),
               lambda s: s['volumes']['db']['holders'].append('other'),
               lambda s: s['volumes']['db'].update(holders=[]),
               lambda s: s['events'].pop(3), lambda s: s['events'].pop(2),
               lambda s: s.update(tail=45), lambda s: s.update(tail=38, events=[])):
    refuse(change)

with batch() as root:
    write(root, 'receipt', dict(PLAN, batch='previous'))
    before = manifest(root)
    invoke(root, 3, [])
    assert manifest(root) == before, 'replaced an unrelated receipt'

for point in range(1, len(FIRST) + 1):
    with batch() as root:
        write(root, 'fault', {'after': FIRST[point - 1], 'exit': True})
        invoke(root, 86, FIRST[:point])
        assert not (root / 'receipt.json').exists()
        # The old system ran again before retry: a file vanished and a new one arrived.
        (root / 'system/cache/.version').unlink()
        (root / 'system/cache/after crash').write_bytes(b'new')
        invoke(root, 0, FIRST[:point] + FIRST + ['seal'])
        intact(root)

with batch() as root:
    write(root, 'fault', {'after': 'seal', 'exit': True})
    invoke(root, 86, FIRST + ['seal'])
    intact(root)
    (root / 'user/db/table again').write_bytes(b'committed after first start')
    before = manifest(root / 'user')
    receipt = (root / 'receipt.json').stat()
    write(root, 'live', dict(live(), started=True, events=[]))
    invoke(root, 0, FIRST + ['seal'])
    invoke(root, 0, FIRST + ['seal'])
    assert before == manifest(root / 'user'), 'receipt replay overwrote newer data'
    assert (root / 'receipt.json').stat().st_ino == receipt.st_ino

for point in (1, 3):
    with batch() as root:
        state = live()
        transient(state)
        write(root, 'fault', {'after': FIRST[point - 1], 'next': state})
        invoke(root, 3, FIRST[:point])
        assert not (root / 'receipt.json').exists()
        invoke(root, 3, FIRST[:point])

with batch() as root:
    write(root, 'fault', {'after': FIRST[1], 'damage': True})
    invoke(root, 3, FIRST[:2])
    assert not (root / 'receipt.json').exists()
    invoke(root, 0, FIRST[:2] + FIRST + ['seal'])
    intact(root)
