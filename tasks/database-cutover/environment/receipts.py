from engine import Receipt


def completed(engine, source):
    return engine.target(source.name) is not None


def record(engine, source, target):
    engine.record(source.name, Receipt(source.uid, target.uid, source.generation))
