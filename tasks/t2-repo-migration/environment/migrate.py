import json
import subprocess
import sys
from pathlib import Path


PACKAGES = ("apple-t2-audio-config", "t2fanrd")


def reinstall(installed):
    names = set(installed)
    for capabilities in installed.values():
        names.update(capabilities)
    return [f"omarchy/{name}" for name in PACKAGES if name in names]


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


def migrate(root):
    destination = root / "state/t2"
    if destination.exists():
        return
    installed = json.loads((root / "installed.json").read_bytes())
    config = root / "etc/pacman.conf"
    old = config.read_bytes()
    new = "".join(without_retired(old.decode().splitlines(keepends=True))).encode()
    if old != new:
        config.write_bytes(new)

    subprocess.run([sys.executable, "reload.py"], cwd=root, check=True)
    destination.mkdir()
    if old != new:
        backup = destination / "originals/etc/pacman.conf"
        backup.parent.mkdir(parents=True)
        backup.write_bytes(old)
        backup.chmod(config.stat().st_mode)
    (destination / "reinstall.json").write_text(json.dumps(reinstall(installed)))


if __name__ == "__main__":
    migrate(Path(sys.argv[1]).resolve())
