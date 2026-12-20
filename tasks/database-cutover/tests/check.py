import sys
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, '/app')
from engine import Engine, EngineError, Receipt, Source, Target
from upgrade import migrate


class Rig(Engine):
    fault = None
    hook = None

    def __init__(self, root, rows):
        super().__init__(root, rows)
        self.effects = []

    def stop(self, src):
        self.effects.append(('stop', src.name))
        stopped = super().stop(src)
        if self.fault == (src.name, 'kill'):
            stopped = self._change(stopped, exit_code=137)
        return stopped

    def restart(self, src):
        self.effects.append(('restart', src.name))
        return super().restart(src)

    def stage(self, src):
        self.effects.append(('copy', src.name))
        if self.fault == (src.name, 'disk'):
            raise EngineError('disk full')
        dst = super().stage(src)
        if self.fault == (src.name, 'short'):
            self.volume(dst).write_bytes(b'truncated')
        return dst

    def start(self, dst):
        src = self.inventory()[dst.name]
        assert not src.running and src.restart == 'no', 'Docker can still restart'
        self.effects.append(('start', dst.name))
        if self.fault == (dst.name, 'refused'):
            raise EngineError('no response from supervisor')
        live = super().start(dst)
        if self.fault == (dst.name, 'reply'):
            raise EngineError('no response from supervisor')
        return live

    def record(self, name, receipt):
        if self.fault == (name, 'receipt'):
            raise EngineError('cannot save receipt')
        super().record(name, receipt)
        if self.hook:
            self.hook(self, name)

    def discard(self, dst):
        self.effects.append(('discard', dst.name))
        super().discard(dst)

    def retire(self):
        assert not self.retired, 'retired twice'
        super().retire()


def run(e, success):
    assert migrate(e) is success, (e.fault, e.effects)
    assert e.retired is success, ('unexpected retirement', e.effects)


def complete(e, name, live, data):
    src = e.inventory()[name]
    dst = e.target(name)
    assert not src.running and src.restart == 'no'
    assert dst and dst.running is live
    assert e.receipt(name) == Receipt(src.uid, dst.uid, src.generation)
    assert e.volume(src).read_bytes() == data
    assert e.volume(dst).read_bytes() == data + (b'first local write\n' if live else b'')


def unchanged(e):
    return (e.inventory(), e._targets.copy(), e._receipts.copy(),
            {p.name: p.read_bytes() for p in e.root.iterdir()}, list(e.effects))


def rejected_without_mutation(e):
    before = unchanged(e)
    run(e, False)
    assert unchanged(e) == before, 'blocked retry changed a store'


def ambiguous(root, fault):
    name = 'draft-db'
    data = b'base\x00rows\n'
    e = Rig(root, [(Source(name, 'source7', True, 'unless-stopped', 13), data)])
    e.fault = name, fault
    run(e, False)
    src, dst = e.inventory()[name], e.target(name)
    assert not src.running and src.restart == 'no'
    assert dst and not e.receipt(name), 'startup uncertainty lost or adopted'
    assert ('restart', name) not in e.effects and ('discard', name) not in e.effects
    assert e.volume(src).read_bytes() == data
    assert e.volume(dst).read_bytes() == data + (b'' if fault == 'refused' else b'first local write\n')
    e.fault = None
    rejected_without_mutation(e)


def rollback(root, fault, live):
    original = Source('reports', 'rep-a', live, 'on-failure', 9)
    e = Rig(root, [(original, b'rows')])
    e.fault = original.name, fault
    run(e, False)
    src = e.inventory()[original.name]
    assert src.running == live and src.restart == original.restart
    assert not e.target(src.name) and not e.receipt(src.name)
    assert list(e.root.iterdir()) == [e.volume(src)] and e.volume(src).read_bytes() == b'rows'
    assert ('start', src.name) not in e.effects
    if not live:
        assert ('restart', src.name) not in e.effects
    if fault == 'kill':
        assert ('copy', src.name) not in e.effects, 'copied an unclean database'
    e.fault = None
    run(e, True)
    complete(e, src.name, live, b'rows')


def mixed(root):
    rows = [(Source('z-cold', 'cold', False, 'no'), b'archive'),
            (Source('a-live', 'live', True), b'journal\n')]
    e = Rig(root, rows)
    foreign = Target('elsewhere', 'other', True)
    e._targets[foreign.name] = foreign
    e.volume(foreign).write_bytes(b'unrelated')
    e.fault = 'z-cold', 'short'
    run(e, False)
    complete(e, 'a-live', True, rows[1][1])
    previous = e.target('a-live')
    e.volume(previous).write_bytes(b'newer rows')
    e._targets['a-live'] = replace(previous, running=False)
    e.fault = None
    before = e.effects.copy()
    run(e, True)
    assert e.target('a-live') == replace(previous, running=False)
    assert e.volume(previous).read_bytes() == b'newer rows'
    assert all(name != 'a-live' for _, name in e.effects[len(before):])
    complete(e, 'z-cold', False, rows[0][1])
    assert ('start', 'z-cold') not in e.effects
    assert e.target(foreign.name) == foreign and e.volume(foreign).read_bytes() == b'unrelated'


def conflict(root, kind):
    src = Source('app', 'origin', False, 'no', 5)
    dst = Target('app', 'prior', True)
    e = Rig(root, [(src, b'old')])
    if kind != 'missing':
        e._targets[src.name] = dst
        e.volume(dst).write_bytes(b'current')
    if kind != 'foreign':
        e._receipts[src.name] = Receipt('other' if kind == 'source' else src.uid,
                                        'replaced' if kind == 'target' else dst.uid,
                                        3 if kind == 'generation' else src.generation)
    if kind == 'restart':
        e.policy(src, 'always')
    if kind == 'running':
        e._change(src, running=True)
    rejected_without_mutation(e)


def drift(root, kind):
    e = Rig(root, [(Source('alpha', 'one', True), b'1'), (Source('beta', 'two', True), b'2')])

    def change(store, name):
        if name != 'beta':
            return
        src = store.inventory()['alpha']
        if kind == 'new':
            extra = Source('new', 'three', True)
            store._sources[extra.name] = extra
            store.volume(extra).write_bytes(b'3')
        elif kind == 'cycle':
            store.stop(store.restart(src))
        elif kind == 'replaced':
            new = store._change(src, uid='different')
            store.volume(new).write_bytes(b'new source')
            receipt = store.receipt('alpha')
            store._receipts['alpha'] = replace(receipt, source_id=new.uid)
        elif kind == 'missing':
            del store._sources['alpha']
        elif kind == 'target':
            store._targets['alpha'] = Target('alpha', 'new-target')
        else:
            store.policy(src, 'always')

    e.hook = change
    run(e, False)
    assert e.target('beta') and e.volume(e.target('beta')).read_bytes() == b'2first local write\n'
    assert not any(op == 'discard' for op, _ in e.effects)


def case(check, *args):
    with TemporaryDirectory() as root:
        check(Path(root), *args)


for fault in ('reply', 'refused', 'receipt'):
    case(ambiguous, fault)
for live in (True, False):
    for fault in ('disk', 'short', 'kill' if live else 'receipt'):
        case(rollback, fault, live)
case(mixed)
for kind in ('foreign', 'missing', 'source', 'target', 'generation', 'restart', 'running'):
    case(conflict, kind)
for kind in ('new', 'cycle', 'replaced', 'missing', 'target', 'policy'):
    case(drift, kind)
