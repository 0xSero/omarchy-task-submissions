#!/bin/bash
set -eu

cat > /app/lib/eld.py <<'PY'
"""Read ALSA ELD procfs snapshots and compute per-card sink label updates."""
import json


def load_snapshot(snapshot_dir):
    meta = json.loads((snapshot_dir / "meta.json").read_text(encoding="utf-8"))
    cards_dir = snapshot_dir / "cards"
    cards = []
    if cards_dir.is_dir():
        for slot in sorted(cards_dir.iterdir()):
            meta_file = slot / "card.json"
            if not meta_file.is_file():
                continue
            card = json.loads(meta_file.read_text(encoding="utf-8"))
            eld_dir = slot / "eld"
            eld_files = {}
            if eld_dir.is_dir():
                for entry in sorted(eld_dir.iterdir()):
                    if entry.is_file():
                        eld_files[entry.name] = entry.read_text(encoding="utf-8")
            card["eld"] = eld_files
            cards.append(card)
    return meta, cards


def apply_card_labels(card, labels):
    jacks = card.get("jacks") or {}
    for port in card["ports"]:
        key = f'{card["id"]}:HDMI{port}'
        jack = jacks.get(str(port))
        if jack is False:
            continue
        fields = {}
        raw = card["eld"].get(f"eld#{port}.0", "")
        for line in raw.splitlines():
            bits = line.split(None, 1)
            if len(bits) == 2:
                fields[bits[0]] = bits[1].strip()
        if (fields.get("monitor_present") == "1"
                and fields.get("eld_valid") == "1"
                and fields.get("monitor_name")):
            labels[key] = fields["monitor_name"]
        elif jack is True:
            labels.pop(key, None)
PY

cat > /app/lib/reconcile.py <<'PY'
"""Atomically publish monitor audio labels and manage per-card recovery."""
import json
import os
from pathlib import Path
import subprocess
import sys

from eld import apply_card_labels, load_snapshot


def restart_consumer(card_id):
    cmd = os.environ.get("OMARCHY_WP_RESTART", "/app/bin/omarchy-wp-restart")
    proc = subprocess.run([cmd, card_id], check=False)
    return proc.returncode == 0


def sync(state_dir, snapshot_dir):
    meta, cards = load_snapshot(snapshot_dir)
    wanted = meta["wanted"]
    matches = [c for c in cards if c["id"] == wanted]
    if len(matches) != 1:
        return False
    card = matches[0]

    path = state_dir / "labels.json"
    old = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    labels = old.copy()
    apply_card_labels(card, labels)
    changed = labels != old
    if changed:
        tmp = state_dir / f".labels.{os.getpid()}.tmp"
        tmp.write_text(json.dumps(labels), encoding="utf-8")
        tmp.replace(path)

    state = state_dir / "recovery.json"
    memo = json.loads(state.read_text(encoding="utf-8")) if state.exists() else {}
    if memo.get("boot") != meta["boot"]:
        memo = {"boot": meta["boot"], "cards": {}}
    now = meta["now"]
    last, pending = memo["cards"].get(wanted, (now - 30, False))
    required = {"Headphones"} | {f"HDMI{p}" for p in card["ports"]}
    profiles = card["profiles"]
    missing = profiles is not None and not required.issubset(profiles)
    if not changed and (now - last < 30 or not (pending or missing)):
        return False
    ok = restart_consumer(wanted)
    memo["cards"][wanted] = [now, (changed or pending) and not ok]
    tmp_state = state_dir / f".recovery.{os.getpid()}.tmp"
    tmp_state.write_text(json.dumps(memo), encoding="utf-8")
    tmp_state.replace(state)
    return ok


if __name__ == "__main__":
    restarted = sync(Path(sys.argv[1]), Path(sys.argv[2]))
    print("restarted" if restarted else "idle")
PY

cat > /app/bin/omarchy-eld-sync <<'SH'
#!/bin/bash
set -euo pipefail

if (( $# != 2 )); then
  echo "Usage: omarchy-eld-sync <state-dir> <snapshot-dir>" >&2
  exit 2
fi

exec python3 /app/lib/reconcile.py "$1" "$2"
SH
chmod 0755 /app/bin/omarchy-eld-sync
