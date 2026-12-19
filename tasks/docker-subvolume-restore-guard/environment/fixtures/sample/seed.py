"""Build the portable sample once at image build time."""
import json
import uuid
from pathlib import Path

sample = Path(__file__).resolve().parent
top = sample / "top"
root = top / "@"
volumes = []


def volume(path, number, parent, source=None):
    path.mkdir(parents=True, exist_ok=True)
    volumes.append(dict(path=str(path.relative_to(top)), id=number, parent=parent,
                        uuid=str(uuid.UUID(int=number)), readonly=source is not None,
                        source_uuid=str(uuid.UUID(int=source)) if source else None))


def put(path, data, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data + "\n")
    path.chmod(mode)


volume(root, 312, 5)
volume(top / "@home", 313, 5)
volume(top / "@log", 314, 5)
volume(root / ".snapshots", 315, 312)
volume(root / "swap", 316, 312)
volume(root / "var/lib/machines", 317, 312)
put(top / "@home/ada/notes", "home")
put(top / "@log/journal", "log")
put(root / "swap/swapfile", "resume extents", 0o600)
put(root / "var/lib/machines/dev/disk", "live machine")
put(root / ".snapshots/info.xml", "<snapshots/>")
put(root / "etc/os-release", "VERSION=rolling")
put(root / "usr/bin/app", "current app", 0o755)
put(root / "etc/live-only", "installed yesterday")

docker = root / "var/lib/docker"
put(docker / "volumes/orders db/_data/base/orders", "order 1042", 0o640)
put(docker / ".engine-id", "live engine", 0o600)
(docker / "volumes/orders db/current").symlink_to("_data/base/orders")
(docker / "tmp").mkdir(mode=0o700)
docker.chmod(0o710)

for number in (12, 19):
    snapshot = root / f".snapshots/{number}/snapshot"
    volume(snapshot, 400 + number, 315, source=312)
    put(snapshot / "etc/os-release", f"VERSION=snapshot-{number}")
    put(snapshot / "usr/bin/app", f"app v{number}", 0o755)
    put(snapshot / "etc/snapshot-only", "old config")
    for child in (".snapshots", "swap", "var/lib/machines"):
        (snapshot / child).mkdir(parents=True)
    if number == 12:
        put(snapshot / "var/lib/docker/volumes/orders db/_data/base/orders", "order 3")
        put(snapshot / "var/lib/docker/obsolete", "retired volume")
    else:
        (snapshot / "var/lib/docker").mkdir()

state = dict(volumes=volumes, units={"docker.service": True, "docker.socket": True},
             next_id=501, events=[])
(sample / "state.json").write_text(json.dumps(state, indent=2))
