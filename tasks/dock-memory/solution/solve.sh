#!/bin/sh
set -eu
cat > /app/desk.py <<'PY'
from collections import Counter

def reconcile(state, outputs, moves):
    counts = Counter(outputs.values())
    ports = {s: p for p, s in outputs.items() if s and counts[s] == 1}
    homes = {name: row["home"] for name, row in state.items()}
    for name, port in moves:
        serial = outputs.get(port)
        if name in homes and serial in ports:
            homes[name] = serial
    return {name: {"home": s, "now": ports.get(s, "eDP-1")}
            for name, s in homes.items()}
PY
