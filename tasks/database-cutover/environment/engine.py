"""Offline engine adapter. All names, IDs and data in this exercise are synthetic."""
from dataclasses import dataclass, replace
from pathlib import Path


class EngineError(Exception):
    pass


@dataclass(frozen=True)
class Source:
    name: str
    uid: str
    running: bool
    restart: str = 'always'
    generation: int = 1
    exit_code: int = 0


@dataclass(frozen=True)
class Target:
    name: str
    uid: str
    running: bool = False


@dataclass(frozen=True)
class Receipt:
    source_id: str
    target_id: str
    generation: int


class Engine:
    """State persists across migrate calls. Only start() can fail after committing.

    For this fixture, restoring policy, restarting Docker and discarding a
    known staging ID always succeed. A failed stage leaves no target.
    """

    def __init__(self, root, rows):
        self.root = Path(root)
        self._sources = {}
        self._targets = {}
        self._receipts = {}
        self._serial = 0
        self.retired = False
        for src, data in rows:
            self._sources[src.name] = src
            self.volume(src).write_bytes(data)

    def volume(self, container):
        return self.root / (container.uid + '.db')

    def inventory(self):
        return self._sources.copy()

    def target(self, name):
        return self._targets.get(name)

    def receipt(self, name):
        return self._receipts.get(name)

    def _change(self, source, **changes):
        if self._sources.get(source.name) != source:
            raise EngineError('source changed')
        new = replace(source, **changes)
        self._sources[source.name] = new
        return new

    def policy(self, source, restart):
        return self._change(source, restart=restart)  # 'no' disables auto-restart

    def stop(self, source):
        if not source.running:
            raise EngineError('already stopped')
        return self._change(source, running=False, generation=source.generation + 1,
                            exit_code=0)

    def restart(self, source):
        return self._change(source, running=True, generation=source.generation + 1)

    def stage(self, source):
        if source.running or self._sources.get(source.name) != source or self.target(source.name):
            raise EngineError('not safe to stage')
        self._serial += 1
        target = Target(source.name, f'copy-{self._serial}')
        self.volume(target).write_bytes(self.volume(source).read_bytes())
        self._targets[source.name] = target
        return target

    def verify(self, source, target):
        if self.volume(target).read_bytes() != self.volume(source).read_bytes():
            raise EngineError('volume mismatch')

    def discard(self, target):
        current = self.target(target.name)
        if not current or current.uid != target.uid:
            raise EngineError('not your copy')
        self.volume(target).unlink()
        del self._targets[target.name]

    def start(self, target):
        if self.target(target.name) != target or target.running:
            raise EngineError('invalid startup')
        live = replace(target, running=True)
        self._targets[target.name] = live
        with self.volume(live).open('ab') as volume:
            volume.write(b'first local write\n')
        return live

    def record(self, name, receipt):
        self._receipts[name] = receipt

    def retire(self):
        self.retired = True
