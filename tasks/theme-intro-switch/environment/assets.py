from pathlib import Path
import os

def inspect_background(link):
    link = Path(link)
    resolved = link.resolve(strict=True)
    clip = resolved.parent / "intros" / (resolved.stem + ".mp4")
    return {
        "link": str(link),
        "raw_target": os.readlink(link),
        "resolved": str(resolved),
        "name": resolved.name,
        "clip": str(clip) if clip.is_file() else None,
    }

def asset_identity(info):
    # BUG: two themes can expose the same basename.
    return info["name"]

