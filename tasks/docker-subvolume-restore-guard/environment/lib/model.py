"""Shared state for the synthetic command line tools. All paths are TOP-relative."""
import json
import os
from pathlib import Path

top = Path(os.environ["TOP"]).resolve()
state_file = Path(os.environ["OMARCHY_BTRFS_STATE"])
state = json.loads(state_file.read_text())
volumes = state["volumes"]


def record(*args):
    docker = top / "@/var/lib/docker"
    state["events"].append({
        "argv": args,
        "units": state["units"].copy(),
        "docker_inode": docker.stat().st_ino if docker.exists() else None,
    })
    state_file.write_text(json.dumps(state, indent=2))


def lookup(path):
    return next((v for v in volumes if v["path"] == path), None)


def containing_id(path):
    for parent in Path(path).parents:
        if volume := lookup(str(parent)):
            return volume["id"]
    return 5
