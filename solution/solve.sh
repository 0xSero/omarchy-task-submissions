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


def _under(path: Path, parent: Path) -> bool:
    return path != parent and path.is_relative_to(parent)


def restore_selected(desk: Desk, selection: list[Key]) -> dict[Key, Path | None]:
    rows = read_catalog(desk)
    restored: dict[Key, Path | None] = {}
    folder_moves: dict[Path, Path] = {}
    ordered = sorted(
        enumerate(selection),
        key=lambda pair: (
            len(rows[pair[1]][0].parts) if pair[1] in rows else 10**9,
            pair[0],
        ),
    )
    for _, key in ordered:
        row = rows.get(key)
        if row is None:
            restored[key] = None
            continue
        original, is_folder = row
        requested = original
        for source, actual in sorted(
            folder_moves.items(), key=lambda pair: len(pair[0].parts), reverse=True
        ):
            if _under(original, source):
                requested = actual / original.relative_to(source)
                break
        try:
            actual = desk.restore_one(key, requested)
        except OSError:
            restored[key] = None
            continue
        restored[key] = actual
        if is_folder:
            folder_moves[original] = actual
    return restored
PY
