"""Build the data behind the combined Trash view."""
from pathlib import Path
from urllib.parse import unquote_plus

from desk import Desk


def read_catalog(desk: Desk):
    items = {}
    for drive, vol in desk.volumes.items():
        for note in (vol.trash / "info").glob("*.trashinfo"):
            slot = note.name.removesuffix(".trashinfo")
            lines = note.read_text(encoding="utf-8").splitlines()
            text = next((s[5:] for s in lines if s.startswith("Path=")), "")
            if text:
                path = Path(unquote_plus(text))
                items[slot] = (vol.trash.parent / path, vol.payload(slot).is_dir())
    return items
