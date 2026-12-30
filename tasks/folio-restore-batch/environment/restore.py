"""Controller for Restore Selected in the Files window."""
from pathlib import Path

from catalog import read_catalog
from desk import Desk, Key


def restore_selected(desk: Desk, selection: list[Key]) -> dict[Key, Path | None]:
    rows = read_catalog(desk)
    restored = {}
    for key in selection:
        row = rows.get(key[1])
        if row is None:
            restored[key] = None
            continue
        original, is_folder = row
        try:
            restored[key] = desk.restore_one(key, original)
        except OSError:
            restored[key] = None
    return restored
