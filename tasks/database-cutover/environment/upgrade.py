from engine import EngineError
from receipts import completed, record


def transfer(engine, original):
    source = original
    target = None
    try:
        if source.running:
            source = engine.stop(source)
        target = engine.stage(source)
        engine.verify(source, target)
        if original.running:
            engine.start(target)
        source = engine.policy(source, 'no')
        record(engine, source, target)
    except EngineError:
        if target:
            engine.discard(target)
        if original.running:
            engine.restart(source)
        raise


def migrate(engine):
    try:
        plan = engine.inventory()
        for name in sorted(plan):
            source = plan[name]
            if not completed(engine, source):
                transfer(engine, source)
        engine.retire()
        return True
    except EngineError:
        return False
