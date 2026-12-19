"""Black-box checks against a new copy of the image fixture for each scenario."""
import json
import os
import resource
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

APP = Path("/app")
MIGRATE = "omarchy-docker-subvol-migrate"
DOCKER = "var/lib/docker"


def tree(root):
    """Include the root, empty directories, link targets and exact file modes."""
    entries = {}
    for p in [root, *root.rglob("*")]:
        mode = p.lstat().st_mode
        data = None
        if stat.S_ISLNK(mode):
            data = os.readlink(p)
        elif stat.S_ISREG(mode):
            data = p.read_bytes()
        entries[str(p.relative_to(root))] = (mode, data)
    return entries


def limit_writes():
    # Allow the small registry and ordinary files, but force a partial DB write.
    resource.setrlimit(resource.RLIMIT_FSIZE, (65536, 65536))


class Guard(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="snapper case ")
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        shutil.copytree(APP / "fixtures/sample", self.work, symlinks=True, dirs_exist_ok=True)
        self.state = self.work / "state.json"
        self.top = self.work / "top"
        self.root = self.top / "@"
        self.docker = self.root / DOCKER
        self.env = dict(os.environ, TOP=str(self.top), ROOT=str(self.root),
                        OMARCHY_BTRFS_STATE=str(self.state),
                        PATH=f"{APP}/bin:{os.environ['PATH']}", PYTHONDONTWRITEBYTECODE="1")

    def read(self):
        return json.loads(self.state.read_text())

    def configure(self, service=True, socket=True):
        state = self.read()
        state["units"] = {"docker.service": service, "docker.socket": socket}
        state["events"] = []
        self.state.write_text(json.dumps(state))
        return state["units"]

    def volumes(self):
        rows = self.read()["volumes"]
        for field in ("path", "id", "uuid"):
            self.assertEqual(len({v[field] for v in rows}), len(rows), field)
        return {v["path"]: v for v in rows}

    def command(self, *argv, expect_failure=False, limit_copy=False):
        result = subprocess.run(argv, env=self.env, cwd=self.work, text=True,
                                capture_output=True, timeout=5, restore_signals=False,
                                preexec_fn=limit_writes if limit_copy else None)
        if expect_failure:
            self.assertGreater(result.returncode, 0, "expected a handled migration failure")
        else:
            self.assertEqual(result.returncode, 0, result.stderr[-1500:])

    def check_units(self, original, original_inode, allow_preflight=False):
        state = self.read()
        self.assertEqual(state["units"], original)
        if allow_preflight and all(event["argv"][1] in ("show", "list", "is-active")
                                   for event in state["events"]):
            for event in state["events"]:
                self.assertEqual(event["docker_inode"], original_inode)
            return
        stopped = set()
        for event in state["events"]:
            tool, op, *args = event["argv"]
            if tool == "systemctl" and op == "stop":
                self.assertEqual(event["docker_inode"], original_inode, "storage changed before stop")
                stopped.update(args)
            if tool == "systemctl" and op == "start":
                self.assertTrue(all(original[name] for name in args), "started inactive unit")
                self.assertEqual(event["docker_inode"], self.docker.stat().st_ino,
                                 "Docker restarted before storage was in place")
            if tool == "btrfs" and op in ("create", "delete", "move"):
                self.assertFalse(any(event["units"].values()), "storage changed with Docker active")
        self.assertTrue({name for name, active in original.items() if active} <= stopped)

    def migration(self, service=True, socket=True, missing=False):
        original = self.configure(service, socket)
        before = tree(self.top)
        volumes = self.volumes()
        inode = None if missing else self.docker.stat().st_ino
        self.command(MIGRATE)
        self.check_units(original, inode)
        after = self.volumes()
        new = after.pop("@/" + DOCKER)
        self.assertEqual(new["parent"], volumes["@"]["id"])
        self.assertFalse(new["readonly"])
        self.assertIsNone(new["source_uuid"])
        self.assertEqual(after, volumes)
        if missing:
            self.assertIn(stat.S_IMODE(self.docker.stat().st_mode), (0o710, 0o711))
            before["@/" + DOCKER] = (self.docker.lstat().st_mode, None)
        self.assertEqual(tree(self.top), before)

    def test_migrate_storage(self):
        db = self.docker / "volumes/orders db/_data/base"
        (db / ".index 2").write_bytes(bytes(range(256)) * 13)
        (db / ".index 2").chmod(0o604)
        (db / "latest").symlink_to(".index 2")
        (db / "empty tables").mkdir(mode=0o750)
        self.docker.chmod(0o711)
        self.migration()

    def test_new_snapshot_excludes_volumes(self):
        self.migration()
        point = self.root / ".snapshots/27/snapshot"
        point.parent.mkdir()
        self.command("btrfs", "subvolume", "snapshot", self.root, point)
        self.assertEqual(list((point / DOCKER).iterdir()), [])
        self.assertEqual(tree(point / "etc"), tree(self.root / "etc"))
        self.assertEqual(tree(point / "usr"), tree(self.root / "usr"))
        (self.docker / "volumes/orders db/_data/base/orders").write_bytes(b"later commit")
        self.restore(27, "812")

    def test_inactive(self):
        self.migration(False, False)

    def test_socket_activation(self):
        self.migration(False, True)

    def test_service_only(self):
        self.migration(True, False)

    def test_no_docker_directory(self):
        shutil.rmtree(self.docker)
        self.migration(missing=True)

    def check_rollback(self, *, limit_copy=False):
        original = self.configure()
        before = tree(self.top)
        volumes = self.volumes()
        inode = self.docker.stat().st_ino
        self.command(MIGRATE, expect_failure=True, limit_copy=limit_copy)
        self.assertEqual(self.docker.stat().st_ino, inode)
        self.assertEqual(tree(self.top), before)
        self.assertEqual(self.volumes(), volumes)
        self.check_units(original, inode, allow_preflight=limit_copy)

    def test_copy_failure(self):
        (self.docker / "volumes/orders db/_data/base/wal").write_bytes(b"wal\0" * 65000)
        self.check_rollback(limit_copy=True)
        # With the limit removed the same input must migrate successfully.
        self.migration()

    def test_create_failure(self):
        # Fail create before it writes anything, preserving the normal event log.
        wrapper = self.work / "btrfs"
        wrapper.write_text("""#!/usr/bin/env python3
import os
import sys

if sys.argv[1:3] == ["subvolume", "create"]:
    sys.path.insert(0, "/app/lib")
    from model import record
    record("btrfs", "create", *sys.argv[3:])
    sys.exit("simulated subvolume creation failure")
os.execv("/app/bin/btrfs", sys.argv)
""")
        wrapper.chmod(0o755)
        self.env["PATH"] = f"{self.work}:{self.env['PATH']}"
        self.check_rollback()
        self.assertTrue(any(event["argv"][:2] == ["btrfs", "create"]
                            for event in self.read()["events"]), "create was never attempted")

    def make_live(self):
        # Set up an already migrated machine independently of the candidate.
        saved = self.work / "saved"
        self.docker.rename(saved)
        self.command("btrfs", "subvolume", "create", self.docker)
        shutil.copytree(saved, self.docker, dirs_exist_ok=True, symlinks=True)
        self.configure()

    def test_already_migrated(self):
        self.make_live()
        before = tree(self.top)
        volumes = self.volumes()
        for _ in range(2):
            self.command(MIGRATE)
            self.assertEqual(tree(self.top), before)
            self.assertEqual(self.volumes(), volumes)
        for event in self.read()["events"]:
            self.assertIn(event["argv"][1], ("show", "list", "is-active"))

    def restore(self, number, tx):
        snapshot = f"@/.snapshots/{number}/snapshot"
        staged = f"@restore-{tx}"
        before = self.volumes()
        # Construct the expected disk independently using the original tree.
        expected = self.work / "expected"
        shutil.copytree(self.top, expected, symlinks=True)
        shutil.copytree(expected / snapshot, expected / staged, symlinks=True)
        children = [path for path, v in before.items() if v["parent"] == before["@"]["id"]]
        for path in children:
            target = expected / staged / path[2:]
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                shutil.rmtree(target)
            (expected / path).rename(target)

        self.command("omarchy-boot-sync", "restore-stage", str(number), tx)
        self.assertEqual(tree(self.top), tree(expected))
        after = self.volumes()
        new = after.pop(staged)
        self.assertEqual(new["source_uuid"], before[snapshot]["uuid"])
        self.assertEqual(new["parent"], 5)
        self.assertFalse(new["readonly"])
        for path, v in before.items():
            if path in children:
                v["parent"] = new["id"]
            if any(path == c or path.startswith(c + "/") for c in children):
                v["path"] = staged + path[1:]
        self.assertEqual(after, {v["path"]: v for v in before.values()})

    def test_old_snapshot(self):
        self.make_live()
        self.restore(12, "20261213123456")

    def test_missing_parents(self):
        self.make_live()
        shutil.rmtree(self.root / ".snapshots/19/snapshot/var/lib")
        self.restore(19, "794")

    def test_other_children(self):
        state = self.read()
        root_id = next(v["id"] for v in state["volumes"] if v["path"] == "@")
        for volume in state["volumes"]:
            if volume["parent"] == root_id:
                volume["parent"] = 487
            if volume["id"] == root_id:
                volume["id"] = 487
        self.state.write_text(json.dumps(state))
        self.make_live()
        cache = self.root / "srv/build cache"
        cache.parent.mkdir()
        self.command("btrfs", "subvolume", "create", cache)
        self.command("btrfs", "subvolume", "create", cache / "layers")
        (cache / "layers/blob").write_bytes(b"cache layer")
        self.restore(19, "108")

    def test_restore_before_migration(self):
        self.restore(12, "009")

    def test_upgrade_then_restore(self):
        self.migration()
        (self.docker / "volumes/orders db/_data/base/orders").write_bytes(b"new commit\x00")
        self.command(MIGRATE)
        self.restore(12, "20261219090100")


if __name__ == "__main__":
    unittest.main(verbosity=2)
