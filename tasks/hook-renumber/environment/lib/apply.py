"""Apply a planned upgrade to an Omarchy post-update.d hook directory."""
import json
from pathlib import Path
import sys

from planner import build_plan


def run(hooks, receipt, incoming_path):
    incoming = json.loads(incoming_path.read_text())
    actions = build_plan(hooks, receipt, incoming)
    for op, name, data, mode in actions:
        path = hooks / name
        if op == "write":
            path.write_bytes(data)
            path.chmod(mode)
        elif op == "unlink":
            path.unlink(missing_ok=True)
    receipt.write_text(json.dumps(incoming))
    return True


if __name__ == "__main__":
    ok = run(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]))
    sys.exit(0 if ok else 1)
