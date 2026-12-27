"""Restore borrowed workspaces after an output returns."""

import json

from compositor import Busy


def restore(desk, journal):
    waiting = json.loads(journal.read_text())
    for key in list(waiting):
        original, _ = waiting[key]
        choices = [original, *range(desk.first, desk.first + 10)]
        target = next((i for i in choices if i not in desk.slots()), None)
        if target is None:
            continue
        try:
            desk.rename(int(key), target)
        except Busy:
            return False
        del waiting[key]
    journal.write_text(json.dumps(waiting))
    return True
