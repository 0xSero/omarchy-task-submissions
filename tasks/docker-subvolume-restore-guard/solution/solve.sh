#!/bin/bash
set -eu
cat > /app/bin/omarchy-docker-subvol-migrate <<'PY'
#!/usr/bin/env python3
"""Move Docker storage out of root snapshots."""
import os
import shutil
import subprocess
from pathlib import Path


def migrate(docker):
    if subprocess.run(["btrfs", "subvolume", "show", docker],
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0:
        return

    units = ("docker.socket", "docker.service")
    active = [unit for unit in units
              if subprocess.run(["systemctl", "is-active", "--quiet", unit]).returncode == 0]
    backup = docker.with_name("docker.old")
    if backup.exists() or backup.is_symlink():
        raise FileExistsError(backup)
    try:
        if active:
            subprocess.run(["systemctl", "stop", *active], check=True)
        docker.parent.mkdir(parents=True, exist_ok=True)
        existed = docker.exists()
        if existed:
            docker.rename(backup)
        created = False
        try:
            subprocess.run(["btrfs", "subvolume", "create", docker], check=True)
            created = True
            if existed:
                shutil.copytree(backup, docker, symlinks=True, dirs_exist_ok=True)
            else:
                docker.chmod(0o710)
        except BaseException:
            if created:
                subprocess.run(["btrfs", "subvolume", "delete", docker], check=True)
            if existed:
                backup.rename(docker)
            raise
        if existed:
            shutil.rmtree(backup)
    finally:
        if active:
            subprocess.run(["systemctl", "start", *active], check=True)


migrate(Path(os.environ["ROOT"]) / "var/lib/docker")
PY
chmod +x /app/bin/omarchy-docker-subvol-migrate

cat > /app/lib/restore_stage.py <<'PY'
"""Model staging and the offline handoff in one operation."""
import shutil
import subprocess


def btrfs(*args):
    return subprocess.check_output(["btrfs", "subvolume", *args], text=True)


def root_children(top):
    info = btrfs("show", top / "@")
    root_id = next(line.split(":", 1)[1].strip() for line in info.splitlines()
                   if line.strip().startswith("Subvolume ID:"))
    children = []
    for line in btrfs("list", top).splitlines():
        fields, path = line.split(" path ", 1)
        if fields.split()[-1] == root_id:
            children.append(path.removeprefix("@/"))
    return children


def stage(top, number, tx):
    root = top / "@"
    staged = top / f"@restore-{tx}"
    source = root / ".snapshots" / number / "snapshot"
    children = root_children(top)
    btrfs("snapshot", source, staged)
    # Prepare the entire destination before detaching anything from @.
    for child in children:
        target = staged / child
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            if child == "var/lib/docker":
                shutil.rmtree(target)
            else:
                target.rmdir()
    for child in children:
        btrfs("move", root / child, staged / child)
PY
