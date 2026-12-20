import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def put(directory, data, origin='local'):
    folder = tree / origin / directory
    folder.mkdir(parents=True, exist_ok=True)
    payload = data if isinstance(data, bytes) else json.dumps(data, indent=2, ensure_ascii=False).encode()
    (folder / 'manifest.json').write_bytes(payload)


def item(key, name, **props):
    return {'id': key, 'name': name, 'schemaVersion': 1} | props


def entry(name, directory, origin='local'):
    return {'name': name, 'origin': origin, 'directory': directory}


def scan():
    files = {p: p.read_bytes() for p in tree.rglob('manifest.json')}
    proc = subprocess.run(['bash', '/app/scan.sh', tree], capture_output=True, timeout=5)
    assert proc.returncode == 0 and proc.stdout, ('scan failed', proc.stderr[:80])
    assert files == {p: p.read_bytes() for p in tree.rglob('manifest.json')}
    return proc.stdout


def snapshot():
    if not cache.exists():
        return None
    info = cache.stat()
    return info.st_ino, info.st_mtime_ns, cache.read_bytes()


def command(serial):
    return [sys.executable, '-B', '/app/publish.py', cache, str(serial)]


def send(data, serial, expected=None, invalid=False):
    before = snapshot()
    reader = cache.open('rb') if before else None
    try:
        proc = subprocess.run(command(serial), input=data, capture_output=True, timeout=5)
        assert (proc.returncode != 0) == invalid, (serial, invalid, proc.stderr[:120])
        if expected is None:
            assert snapshot() == before, 'stale or interrupted stream published'
        else:
            assert json.loads(cache.read_text()) == {'serial': serial, 'plugins': expected}
        if reader:
            assert reader.read() == before[-1], 'in-place cache publication'
    finally:
        if reader:
            reader.close()


with TemporaryDirectory(prefix='shell scan ') as tmp:
    root = Path(tmp)
    tree = root / 'plugins'
    cache = root / 'widget cache'
    for category in ('bundled', 'local'):
        (tree / category).mkdir(parents=True)
    empty = scan()
    send(b'', 1, invalid=True)
    send(empty[:-1], 1, invalid=True)
    send(empty, 1, {})
    put('time', item('omarchy.time', 'Clock'), 'bundled')
    put('z', item('demo.text', 'Packaged'), 'bundled')
    put('a', item('demo.text', 'Local'))
    put('custom', item('omarchy.other', 'Not bundled'))
    put('folder\nwith space\n', item('local.line', 'Line\nBreak', origin='ignored'))
    put('weather 雨', item('example.sky', 'Café', directory='ignored'))
    put('z-last', item('example.sky', 'Later'))
    put('.partial', item('unused.tmp', 'Staging'))
    put('extra/subdir', item('other.nested', 'Not immediate'))
    data = scan()
    expected = {'omarchy.time': entry('Clock', 'time', 'bundled'),
                'demo.text': entry('Packaged', 'z', 'bundled'),
                'local.line': entry('Line\nBreak', 'folder\nwith space\n'),
                'example.sky': entry('Café', 'weather 雨')}
    send(data, 2, expected)
    # An invalid manifest is a local error, not permission to lose later entries.
    for index, payload in enumerate([
        b'not JSON\nEND\nBEGIN local ghost\n{}\nEND\n', b'\x00\x81', b'', b'[]',
        item('bad.id', 'Old', schemaVersion=True), item('bad.id', 'New', schemaVersion=2),
        item('bad..id', 'Double dot'), item('bad.id', '\t '), item('bad/id', 'Slash'),
        item('bad', 'Bare'), item('Bad.id', 'Uppercase'), item('x.y', 5),
    ]):
        put(f'b-{index}', payload)
    put('zz', item('x.y', 'Tail'))
    expected['x.y'] = entry('Tail', 'zz')
    mixed = scan()
    shutil.rmtree(tree)
    send(mixed, 8, expected)
    send(empty, 8)
    send(data, 6)
    cuts = {1, len(mixed) // 2, len(mixed) - 1, len(mixed) - 2}
    cuts.update(i + 1 for i, c in enumerate(mixed) if c == 10 and i < len(mixed) - 1)
    for cut in sorted(cuts)[::max(1, len(cuts) // 12)] + [len(mixed) - 1]:
        send(mixed[:cut], 9, invalid=True)
    send(mixed + b'extra', 10, invalid=True)
    send(mixed + empty, 11, invalid=True)
    send(empty, 12, {})

    # The older reader cannot reserve publication while the producer is paused.
    older = subprocess.Popen(command(13), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE)
    try:
        older.stdin.write(data[:-1])
        older.stdin.flush()
        send(mixed, 14, expected)
        winning = snapshot()
        older.communicate(data[-1:], timeout=5)
        assert older.returncode == 0
        assert snapshot() == winning, 'late completion replaced a newer registry'
    finally:
        if older.returncode is None:
            older.kill()
            older.wait()
