"""Offline Docker storage adapter. The fixture supplies all JSON and directories."""
import json
import os
import shutil
import stat
from pathlib import Path


def manifest(root):
    result = {}
    links = {}
    for path in [root, *sorted(root.rglob('*'))]:
        name = str(path.relative_to(root))
        info = path.lstat()
        mode = stat.S_IMODE(info.st_mode)
        if path.is_symlink():
            result[name] = ('link', os.readlink(path))
        elif path.is_dir():
            result[name] = ('dir', mode)
        else:
            first = links.setdefault((info.st_dev, info.st_ino), name)
            result[name] = ('file', mode, first, path.read_bytes())
    return result


class Store:
    def __init__(self, root):
        self._root = Path(root)
        self.plan = self._read('plan')
        self.receipt = self._read('receipt') if self._file('receipt').exists() else None
        self.work = self._root / 'work'

    def _file(self, name):
        return self._root / (name + '.json')

    def _read(self, name):
        return json.loads(self._file(name).read_bytes())

    def _publish(self, name, obj):
        temp = self._root / ('.' + name + '.new')
        temp.write_text(json.dumps(obj))
        temp.replace(self._file(name))

    def inspect(self):
        return self._read('live')

    def source(self, name):
        return self._root / 'system' / name

    def destination(self, name):
        return self._root / 'user' / name

    def install(self, name):
        """Publish work/NAME, consuming it. Existing files belong to the live volume."""
        target = self.destination(name)
        incoming = self.work / name
        if not incoming.is_dir() or incoming.is_symlink():
            raise OSError('no staged volume')
        shutil.rmtree(target)
        incoming.rename(target)
        self._boundary('install:' + name, target)

    def seal(self, receipt):
        self._publish('receipt', receipt)
        self._boundary('seal')

    def clean(self):
        if self.work.exists():
            shutil.rmtree(self.work)

    def _boundary(self, event, target=None):
        with (self._root / 'actions').open('a') as log:
            print(event, file=log)
        if not self._file('fault').exists():
            return
        fault = self._read('fault')
        if fault['after'] != event:
            return
        self._file('fault').unlink()
        if 'next' in fault:
            self._publish('live', fault['next'])
        if fault.get('damage'):
            (target / 'extra').write_bytes(b'incomplete transfer')
        if fault.get('exit'):
            os._exit(86)
