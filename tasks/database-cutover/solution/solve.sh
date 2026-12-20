#!/bin/bash
set -eu
cat > /app/upgrade.py <<'PY'
from engine import EngineError
from receipts import completed, record


def transfer(engine, original):
    source = original
    target = None
    attempted = False
    try:
        source = engine.policy(source, 'no')
        if source.running:
            source = engine.stop(source)
            if source.exit_code == 137:
                raise EngineError('forced shutdown')
        target = engine.stage(source)
        engine.verify(source, target)
        if original.running:
            # Even an unsuccessful reply can follow a committed write.
            attempted = True
            engine.start(target)
        record(engine, source, target)
    except EngineError:
        if not attempted:
            if target:
                engine.discard(target)
            if source.restart != original.restart:
                source = engine.policy(source, original.restart)
            if original.running and not source.running:
                engine.restart(source)
        raise


def migrate(engine):
    try:
        plan = engine.inventory()
        for name in sorted(plan):
            source = plan[name]
            if not completed(engine, source):
                transfer(engine, source)
        live = engine.inventory()
        if live.keys() != plan.keys():
            return False
        for name, source in live.items():
            if source.uid != plan[name].uid or not completed(engine, source):
                return False
        engine.retire()
        return True
    except EngineError:
        return False
PY

cat > /app/receipts.py <<'PY'
from engine import EngineError, Receipt


def completed(engine, source):
    target = engine.target(source.name)
    receipt = engine.receipt(source.name)
    if not target and not receipt:
        return False
    if (not target or source.running or source.restart != 'no' or
            receipt != Receipt(source.uid, target.uid, source.generation)):
        raise EngineError('incomplete or stale handoff')
    return True


def record(engine, source, target):
    engine.record(source.name, Receipt(source.uid, target.uid, source.generation))
PY
