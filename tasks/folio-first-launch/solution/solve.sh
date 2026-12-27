#!/bin/bash
set -eu
cat > /app/migrate.py <<'PY'
"""Import local pins only when both the source and the output are settled."""

import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile


def pins(data):
    seen = set()
    for line in data.decode("utf-8").split("\n"):
        uri, _, label = line.removesuffix("\r").lstrip(" \t").partition(" ")
        if not uri.startswith("file:///"):
            continue
        if re.search(r"[\x00-\x1f\x7f?#]|%(?![0-9A-Fa-f]{2})", uri):
            continue
        key = re.sub(r"/+", "/", uri[7:]).rstrip("/")
        if key not in seen:
            seen.add(key)
            yield {"uri": uri, "label": label.strip()}


def migrate(app):
    root = Path(os.getenv("XDG_CONFIG_HOME") or Path.home() / ".config")
    source = root / "gtk-3.0" / "bookmarks"
    target = root / "folio" / "bookmarks.json"
    if os.path.lexists(target) or not source.is_file() or not app.installed:
        return 0
    if app.installed == "gtk":
        return 0 if os.getenv("OMARCHY_UPGRADE_TO_QUATTRO_LIVE") == "1" else 75
    if "gtk" in app.windows:
        return 0

    snapshot = source.read_bytes()
    target.parent.mkdir(exist_ok=True, parents=True)
    temp = NamedTemporaryFile(dir=target.parent, delete=False)
    stage = Path(temp.name)
    try:
        with temp:
            temp.write(json.dumps(list(pins(snapshot)), ensure_ascii=False).encode("utf-8"))
        app.preview(stage)
        if os.path.lexists(target):
            return 0
        if not source.is_file() or source.read_bytes() != snapshot:
            return 75
        try:
            app.publish(stage, target, os.link)
        except OSError:
            return 0 if os.path.lexists(target) else 1
        return 0
    finally:
        stage.unlink(missing_ok=True)
PY
