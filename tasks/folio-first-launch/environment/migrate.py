"""One-time sidebar migration."""

import json
import os
from pathlib import Path


def migrate(app):
    root = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
    source = root / "gtk-3.0" / "bookmarks"
    target = root / "folio" / "bookmarks.json"
    if target.exists() or not source.exists() or not app.installed:
        return 0
    items = []
    for line in source.read_text().splitlines():
        if line.startswith("file:///"):
            parts = line.split()
            items.append({"uri": parts[0], "label": parts[1] if len(parts) > 1 else ""})
    target.parent.mkdir(parents=True, exist_ok=True)
    stage = target.with_suffix(".tmp")
    stage.write_text(json.dumps(items))
    app.preview(stage)
    app.publish(stage, target, os.replace)
    return 0
