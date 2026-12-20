#!/bin/bash
set -eu
cat > /app/migrate.py <<'PY'
import glob
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


PACKAGES = ("apple-t2-audio-config", "t2fanrd")


def reinstall(installed):
    return [f"omarchy/{name}" for name in PACKAGES if name in installed]


def without_retired(lines):
    keep = []
    retired = False
    for line in lines:
        text = line.strip()
        if text.startswith("[") and text.endswith("]"):
            retired = text == "[arch-mact2]"
        if not retired:
            keep.append(line)
    return keep


def configuration(root):
    sources = {}
    effective = []

    def expand(path):
        path = path.resolve()
        if path not in sources:
            sources[path] = path.read_bytes().decode().splitlines(keepends=True)
        # Aliases share the file to edit, not the surrounding section.
        for raw in sources[path]:
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            key, equals, value = line.partition("=")
            if equals and key.strip() == "Include":
                pattern = value.strip().lstrip("/")
                for match in sorted(glob.glob(pattern, root_dir=root)):
                    expand(root / match)
            else:
                effective.append(line)

    expand(root / "etc/pacman.conf")
    return sources, effective


def migrate(root):
    destination = root / "state/t2"
    if destination.exists():
        return
    installed = json.loads((root / "installed.json").read_bytes())
    sources, before = configuration(root)
    with tempfile.TemporaryDirectory(dir=destination.parent) as stage:
        pending = Path(stage) / "t2"
        pending.mkdir()
        saved = {}
        try:
            for path, lines in sources.items():
                retained = without_retired(lines)
                if retained == lines:
                    continue
                backup = pending / "originals" / path.relative_to(root)
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, backup)
                saved[path] = backup
                path.write_bytes("".join(retained).encode())

            _, after = configuration(root)
            if after != without_retired(before):
                raise SystemExit("Retiring arch-mact2 would change another section")
            subprocess.run([sys.executable, "reload.py"], cwd=root, check=True)
            (pending / "reinstall.json").write_text(json.dumps(reinstall(installed)))
            pending.rename(destination)
        finally:
            if not destination.exists():
                for path, backup in saved.items():
                    shutil.copy2(backup, path)


if __name__ == "__main__":
    migrate(Path(sys.argv[1]).resolve())
PY
