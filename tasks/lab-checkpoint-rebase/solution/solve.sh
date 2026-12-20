#!/bin/bash
set -eu
cd /app
python - <<'PY'
from pathlib import Path

path = Path("lab.py")
code = path.read_text()
code = code.replace('''    live = {pool["gold"], pool["work"]["file"]}
    live.update(layer["file"] for layer in pool["saved"].values())
    for path in OBJECTS.iterdir():
        if path.name not in live:
            path.unlink()

    cut("staged")
    pending.replace(CATALOG)
    cut("published")
''', '''    cut("staged")
    pending.replace(CATALOG)
    cut("published")

    live = {pool["gold"], pool["work"]["file"]}
    live.update(layer["file"] for layer in pool["saved"].values())
    for path in OBJECTS.iterdir():
        if path.name not in live:
            path.unlink()
''')
code = code.replace('''            block = disk.get(key, ZERO).copy()
            for i, byte in enumerate(mask):
                if byte is not None:
                    block[i] = byte
''', '''            block = apply(disk.get(key, ZERO), mask)
''')
code = code.replace('''def write_block(pool, key, block):
    work = pool["work"]
    base = view(pool, work["parent"]).get(key, ZERO)
    changes = get(work["file"])
    if block == base:
        changes.pop(key, None)
    else:
        changes[key] = [None if a == b else a for a, b in zip(block, base)]
    work["file"] = put(changes)


def replace_gold(pool, disk):
''', '''def apply(base, mask):
    return [a if b is None else b for a, b in zip(base, mask)]


def record(changes, key, block, base):
    if block == base:
        changes.pop(key, None)
    else:
        changes[key] = [None if a == b else a for a, b in zip(block, base)]


def write_block(pool, key, block):
    work = pool["work"]
    base = view(pool, work["parent"]).get(key, ZERO)
    changes = get(work["file"])
    record(changes, key, block, base)
    work["file"] = put(changes)


def replace_gold(pool, disk):
    if pool["saved"]:
        old = get(pool["gold"])
        changed = [k for k in old.keys() | disk.keys() if old.get(k) != disk.get(k)]
        # Children still inherit the same logical bytes from their saved parent.
        for layer in pool["saved"].values():
            if layer["parent"] != "gold" or not changed:
                continue
            changes = get(layer["file"])
            for key in changed:
                block = old.get(key, ZERO)
                if key in changes:
                    block = apply(block, changes[key])
                record(changes, key, block, disk.get(key, ZERO))
            layer["file"] = put(changes)

''')
path.write_text(code)
PY
