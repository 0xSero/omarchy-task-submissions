"""Publish monitor audio labels and restart the card's WirePlumber consumer."""
import json
import os
from pathlib import Path
import subprocess
import sys

from eld import load_snapshot, parse_card_labels


def restart_consumer(card_id):
    cmd = os.environ.get("OMARCHY_WP_RESTART", "/app/bin/omarchy-wp-restart")
    proc = subprocess.run([cmd, card_id], check=False)
    return proc.returncode == 0


def sync(state_dir, snapshot_dir):
    _, cards = load_snapshot(snapshot_dir)
    card = cards[0]
    path = state_dir / "labels.json"
    labels = parse_card_labels(card)
    text = json.dumps(labels)
    if path.exists() and path.read_text(encoding="utf-8") == text:
        return False
    path.write_text(text, encoding="utf-8")
    return restart_consumer(card["id"])


if __name__ == "__main__":
    restarted = sync(Path(sys.argv[1]), Path(sys.argv[2]))
    print("restarted" if restarted else "idle")
