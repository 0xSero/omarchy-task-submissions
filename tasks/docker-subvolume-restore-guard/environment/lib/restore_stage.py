"""Model staging and the offline handoff in one operation."""
import subprocess


def btrfs(*args):
    return subprocess.check_output(["btrfs", "subvolume", *args], text=True)


def root_children(top):
    children = []
    for line in btrfs("list", top).splitlines():
        path = line.split()[-1]
        if path.startswith("@/") and path.count("/") == 1:
            children.append(path[2:])
    return children


def stage(top, number, tx):
    root = top / "@"
    staged = top / f"@restore-{tx}"
    source = root / ".snapshots" / number / "snapshot"
    btrfs("snapshot", source, staged)
    for child in root_children(top):
        target = staged / child
        if target.exists():
            target.rmdir()
        btrfs("move", root / child, target)
