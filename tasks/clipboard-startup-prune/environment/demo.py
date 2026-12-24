"""Run a cold start and a delayed cleanup on synthetic clipboard data."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from history import History
from store import Store

with tempfile.TemporaryDirectory() as root:
    store = Store(root)
    store.save([{"type": "text", "text": "yesterday"}])
    panel = History(store, 3)
    shot = store.capture(b"screen one")
    panel.capture(shot)
    print("History before load:", store.history.read_text())
    panel.loaded(json.loads(store.history.read_text()))
    print("Rows after load:", [r["type"] for r in panel.rows])

    panel.clear()
    new_shot = store.capture(b"screen one")
    print("Same path:", shot["path"] == new_shot["path"])
    print("New inode:", shot["inode"] != new_shot["inode"])
    for job in store.jobs:
        subprocess.run([sys.executable, Path(__file__).with_name("prune.py"), root],
                       input=job, text=True, check=True)
    print("Recapture survived:", Path(new_shot["path"]).exists())
