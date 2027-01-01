from pathlib import Path

EXTS = (".jpg", ".raf", ".xmp")


def import_shot(card, library, state, volume, relative, publish):
    stem = Path(relative).name
    for ext in EXTS:
        source = card / (relative + ext)
        dest = library / (stem + ext)
        if source.exists() and not dest.exists():
            publish(source, dest)
    return stem
