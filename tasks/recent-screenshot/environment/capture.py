"""Called after a screenshot operation, including copy-only and failed saves."""
from recent import record


def finish(result, history):
    if result.remember and result.requested and not result.copied:
        record(history, result.requested, result.when)
    return result
