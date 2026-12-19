#!/bin/bash
set -eu

cat > /app/lib/planner.py <<'PY'
"""Validate and plan an atomic hook pack upgrade without mutating disk."""
import json
import stat


def build_plan(hooks, receipt, incoming):
    old = json.loads(receipt.read_bytes().decode("utf-8"))
    owned = {name for name, _ in old.values()}
    live = {}
    for ident, (name, shipped) in old.items():
        path = hooks / name
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode):
            return None
        data = path.read_bytes()
        if ident not in incoming and data != shipped.encode("utf-8"):
            return None
        live[ident] = (name, data, stat.S_IMODE(info.st_mode))

    # A disabled plugin reserves its new name but produces no output file.
    writes = {}
    for ident, (name, text) in incoming.items():
        path = hooks / name
        if name not in owned and (path.is_symlink() or path.exists()):
            return None
        new = text.encode("utf-8")
        if ident not in old:
            writes[name] = (new, 0o755)
        elif ident in live:
            _, data, mode = live[ident]
            base = old[ident][1].encode("utf-8")
            if data != base and base != new and data != new:
                return None
            writes[name] = (new if data == base else data, mode)

    removals = [old_name for old_name, _, _ in live.values()]
    return removals, writes
PY

cat > /app/lib/apply.py <<'PY'
"""Apply a validated hook pack upgrade to post-update.d."""
import json
from pathlib import Path
import sys

from planner import build_plan


def run(hooks, receipt, incoming_path):
    incoming = json.loads(incoming_path.read_bytes().decode("utf-8"))
    plan = build_plan(hooks, receipt, incoming)
    if plan is None:
        return False
    removals, writes = plan
    # All live source bytes are in memory, so cyclic swaps need no temp files.
    for name in removals:
        (hooks / name).unlink()
    for name, (data, mode) in writes.items():
        target = hooks / name
        target.write_bytes(data)
        target.chmod(mode)
    receipt.write_bytes(json.dumps(incoming).encode("utf-8"))
    return True


if __name__ == "__main__":
    ok = run(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
    sys.exit(0 if ok else 1)
PY

cat > /app/bin/omarchy-hook-upgrade <<'SH'
#!/bin/bash
set -euo pipefail

if (( $# != 3 )); then
  echo "Usage: omarchy-hook-upgrade <hooks-dir> <receipt.json> <incoming.json>" >&2
  exit 2
fi

exec python3 /app/lib/apply.py "$1" "$2" "$3"
SH
chmod 0755 /app/bin/omarchy-hook-upgrade
