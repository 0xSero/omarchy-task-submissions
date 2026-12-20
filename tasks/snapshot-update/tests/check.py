"""Replay installation maintenance, then observe the package and rotation phases."""
import re
import subprocess
import tempfile
from pathlib import Path


def contents(root):
    return {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def check(root, limit, budget, retired_count):
    registry = root / "boot-images/registered"
    registry.parent.mkdir(parents=True)
    current = "/boot/main.efi"
    recovery = "/boot/second kernel.efi"
    unavailable = "/media/rescue kit/fallback.efi"
    gone = [f"/boot/old-{i}.efi" for i in range(retired_count)]
    survivors = [recovery, unavailable, current]
    registry.write_text("\n".join([recovery, *gone, unavailable, current]) + "\n")
    # A file restored since retirement and an unregistered removal are both valid.
    (registry.parent / "retired").write_text("\n".join([current, *gone, "/boot/other.efi"]) + "\n")
    snapshots = root / "boot/snapshots"
    snapshots.mkdir(parents=True)
    for image in [current, recovery]:
        (root / image[1:]).write_text(image)
    for number in range(limit):
        (snapshots / f"{number}.efi").write_text(f"snapshot {number}\n")
    config = root / "etc/default/limine"
    config.parent.mkdir(parents=True)
    config.write_text(f'# MAX_SNAPSHOT_ENTRIES=1\nMAX_SNAPSHOT_ENTRIES="{budget}" # menu budget\n'
                      'ENABLE_NOTIFICATION=yes\nMAX_SNAPSHOT_ENTRIES_BACKUP=2\n')
    profile = root / "etc/snapper/configs/root"
    profile.parent.mkdir(parents=True)
    profile.write_text(f'NUMBER_LIMIT_IMPORTANT="12"\nNUMBER_LIMIT="{limit}"\n')
    before = contents(root)
    subprocess.run(["/app/prepare-update", root], check=True)

    # Replay the signing pass once the removable volume returns.
    removable = root / unavailable[1:]
    removable.parent.mkdir(parents=True, exist_ok=True)
    removable.write_text("remounted\n")
    targets = registry.read_text().splitlines()
    assert targets == survivors, f"wrong signing registration list: {targets}"
    assert all((root / p[1:]).is_file() for p in targets)

    # Snapper creates before it prunes. Observe the menu at both boundaries.
    new = snapshots / f"{limit}.efi"
    new.write_text("new snapshot\n")
    line = re.search(r"""(?m)^[ \t]*MAX_SNAPSHOT_ENTRIES[ \t]*=[ \t]*["']?(\d+)""", config.read_text())
    assert line, "missing Limine menu budget"
    capacity = int(line[1])
    assert capacity >= len(list(snapshots.iterdir())), "menu truncates at creation"
    assert capacity == max(limit + 1, budget), "menu budget does not match rotation policy"
    (snapshots / "0.efi").unlink()
    assert len(list(snapshots.iterdir())) == limit

    # Only the registration list and the active numeric setting are repair targets.
    changed = contents(root)
    for path in [registry, config, removable, new, snapshots / "0.efi"]:
        before.pop(path.relative_to(root), None)
        changed.pop(path.relative_to(root), None)
    assert before == changed, "unrelated installation files changed"
    text = config.read_text()
    for preserved in ["# MAX_SNAPSHOT_ENTRIES=1", "# menu budget", "ENABLE_NOTIFICATION=yes",
                      "MAX_SNAPSHOT_ENTRIES_BACKUP=2"]:
        assert preserved in text, f"lost setting or comment: {preserved}"
    after = contents(root)
    subprocess.run(["/app/prepare-update", root], check=True)
    assert contents(root) == after, "repair is not stable across updates"


for case in [(5, 5, 1), (8, 5, 2), (3, 10, 0)]:
    with tempfile.TemporaryDirectory(prefix="boot fixture ") as directory:
        check(Path(directory), *case)
