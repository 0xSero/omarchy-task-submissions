#!/bin/bash
set -eu
cat > /app/restore.py <<'PY'
"""Plan every return before spending any fallback slots."""

import json

from compositor import Busy


def assign(desk, records):
    slots = desk.slots()
    block = range(desk.first, desk.first + 10)
    free = {i for i in block if i not in slots or not slots[i][1]}
    for _, target in records.values():
        free.discard(target)

    for record in records.values():
        original, target = record
        if target is None and original in free:
            record[1] = original
            free.remove(original)

    for key in sorted(records, key=int):
        if records[key][1] is None and free:
            preferred = desk.first + int(key) - 1
            target = preferred if preferred in free else min(free)
            records[key][1] = target
            free.remove(target)


def relocate(desk, source, target):
    slots = desk.slots()
    if target in slots and slots[target][0] == "persistent":
        for group in slots[source][1]:
            desk.send(group[0], target)
    else:
        if target in slots:
            desk.vacate(target)
        desk.rename(source, target)


def restore(desk, journal):
    records = json.loads(journal.read_text())
    assign(desk, records)
    focus, grouping = desk.focus(), desk.grouping()
    try:
        for key in list(records):
            target = records[key][1]
            if target is not None:
                desk.set_grouping(False)
                relocate(desk, int(key), target)
                del records[key]
    except Busy:
        return False
    finally:
        desk.set_grouping(grouping)
        desk.show(focus)
        journal.write_text(json.dumps(records))
    return True
PY
