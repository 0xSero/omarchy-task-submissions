#!/bin/bash
set -eu
cat > /app/roll.py <<'PY'
import hashlib
import json
from pathlib import Path

EXTS = (".jpg", ".raf", ".xmp")


def signature(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def import_shot(card, library, state, volume, relative, publish):
    src = {e: card / (relative + e) for e in EXTS if (card / (relative + e)).exists()}
    contents = {e: signature(p) for e, p in src.items()}
    key = json.dumps([volume, relative, contents], sort_keys=True)
    index = state / "roll.json"
    db = json.loads(index.read_text()) if index.exists() else {"active": {}, "taken": []}
    stem = db["active"].get(key)
    if stem is not None:
        for ext in EXTS:
            p = library / (stem + ext)
            if p.exists() and (ext not in contents or signature(p) != contents[ext]):
                stem = None
                break
    if stem is None:
        base = Path(relative).name
        stem, i = base, 1
        while stem in db["taken"] or any((library / (stem + e)).exists() for e in EXTS):
            i += 1
            stem = f"{base}~{i}"
        db["active"][key] = stem
        db["taken"].append(stem)
        pending = state / "new"
        pending.write_text(json.dumps(db))
        pending.replace(index)
    for ext, path in src.items():
        dest = library / (stem + ext)
        if not dest.exists():
            publish(path, dest)
    return stem
PY
