#!/bin/sh
set -eu

APP_ROOT=${APP_ROOT:-/app}
mkdir -p "$APP_ROOT"

cat > "$APP_ROOT/catalog.py" <<'PY'
"""Build the data behind the combined Trash view."""
from pathlib import Path
from urllib.parse import unquote

from desk import Desk, Key


def read_catalog(desk: Desk) -> dict[Key, tuple[Path, bool]]:
    items: dict[Key, tuple[Path, bool]] = {}
    for drive, volume in desk.volumes.items():
        for note in (volume.trash / "info").glob("*.trashinfo"):
            slot = note.name.removesuffix(".trashinfo")
            lines = note.read_text(encoding="utf-8").splitlines()
            encoded = next((line[5:] for line in lines if line.startswith("Path=")), "")
            if not encoded:
                continue
            recorded = Path(unquote(encoded))
            original = recorded if recorded.is_absolute() else volume.root / recorded
            items[(drive, slot)] = (original, volume.payload(slot).is_dir())
    return items
PY

cat > "$APP_ROOT/restore.py" <<'PY'
"""Controller for Restore Selected in the Files window."""
from pathlib import Path

from catalog import read_catalog
from desk import Desk, Key


def restore_selected(desk: Desk, selection: list[Key]) -> dict[Key, Path | None]:
    rows = read_catalog(desk)
    restored: dict[Key, Path | None] = {}
    # A failed folder also establishes a boundary. Its children must not
    # accidentally land inside the live tree that happens to share its name.
    folders: dict[tuple[str, Path], Path | None] = {}
    ordered = sorted(selection, key=lambda key: len(rows[key][0].parts) if key in rows else 0)
    for key in ordered:
        row = rows.get(key)
        if row is None:
            restored[key] = None
            continue
        original, is_folder = row
        drive = key[0]
        requested: Path | None = original
        for parent in original.parents:
            if (drive, parent) in folders:
                base = folders[drive, parent]
                requested = None if base is None else base / original.relative_to(parent)
                break
        try:
            actual = None if requested is None else desk.restore_one(key, requested)
        except OSError:
            actual = None
        restored[key] = actual
        if is_folder:
            folders[drive, original] = actual
    return restored
PY
