"""Separate, offline verifier for default/systemd/system-sleep/unmount-fuse (PR #4940)."""

import os
import random
import shutil
import socket
import subprocess
import time
from pathlib import Path

HOOK = "/app/omarchy/default/systemd/system-sleep/unmount-fuse"
WORK = Path("/logs/verifier/cases")


def octal_escape(path: str) -> str:
    return path.replace("\\", "\\134").replace(" ", "\\040").replace("\t", "\\011")


class Case:
    def __init__(self, name: str):
        self.name = name
        self.dir = WORK / name
        if self.dir.exists():
            shutil.rmtree(self.dir)
        self.dir.mkdir(parents=True)
        self.mounts = self.dir / "mounts"
        self.run_user = self.dir / "run-user"
        self.run_user.mkdir()
        self.log = self.dir / "calls.log"
        self.log.write_text("")
        self.sockets: list[socket.socket] = []

    def write_mounts(self, entries: list[tuple[str, str, str]]) -> None:
        lines = [f"{src} {octal_escape(mp)} {fstype} rw,nosuid,nodev 0 0\n" for src, mp, fstype in entries]
        self.mounts.write_text("".join(lines))

    def add_user_bus_socket(self, uid: str) -> Path:
        udir = self.run_user / uid
        udir.mkdir(parents=True, exist_ok=True)
        bus = udir / "bus"
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.bind(str(bus))
        s.listen(1)
        self.sockets.append(s)
        return udir

    def run_hook(self, phase: str, action: str = "suspend", extra_env: dict | None = None, timeout: float = 10.0) -> tuple[int, float]:
        env = {
            "HOME": "/home/demo",
            "OMARCHY_MOUNTS_FILE": str(self.mounts),
            "OMARCHY_RUN_USER_DIR": str(self.run_user),
            "OMARCHY_POST_DELAY": "0.3",
            "FUSE_CALLS_LOG": str(self.log),
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "LANG": "C.UTF-8",
        }
        if extra_env:
            env.update(extra_env)
        t0 = time.monotonic()
        res = subprocess.run(
            [HOOK, phase, action],
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
        )
        return res.returncode, time.monotonic() - t0

    def calls(self) -> list[str]:
        return [line for line in self.log.read_text().splitlines() if line.strip()]

    def close(self) -> None:
        for s in self.sockets:
            try:
                s.close()
            except OSError:
                pass


def test_pre_selective_unmount_and_octal_unescaping() -> None:
    c = Case("pre-selective-unescape")
    try:
        c.write_mounts([
            ("/dev/nvme0n1p2", "/", "ext4"),
            ("fusectl", "/sys/fs/fuse/connections", "fusectl"),
            ("portal", "/run/user/1000/doc", "fuse.portal"),
            ("sshfs#box:/data", "/home/demo/Remote Data", "fuse.sshfs"),
            ("gvfsd-fuse", "/run/user/1000/gvfs", "fuse.gvfsd-fuse"),
            ("gvfsd-fuse", "/run/user/1001/gvfs space mount", "fuse.gvfsd-fuse"),
            ("gvfsd-fuse", "/run/user/1002/gvfs\ttab", "fuse.gvfsd-fuse"),
        ])
        rc, _ = c.run_hook("pre", "suspend")
        assert rc == 0, f"{c.name}: exited {rc}"
        lines = c.calls()
        expected = [
            "fusermount3|-uz|/run/user/1000/gvfs",
            "fusermount3|-uz|/run/user/1001/gvfs space mount",
            "fusermount3|-uz|/run/user/1002/gvfs\ttab",
        ]
        assert lines == expected, f"{c.name}: expected {expected!r}, got {lines!r}"
        print(f"PASS {c.name}")
    finally:
        c.close()


def test_pre_fallback_and_nonfatal_failure() -> None:
    # 1. fusermount3 fails -> falls back to fusermount -uz
    c = Case("pre-fusermount-fallback")
    try:
        c.write_mounts([
            ("gvfsd-fuse", "/run/user/1000/gvfs", "fuse.gvfsd-fuse"),
            ("gvfsd-fuse", "/run/user/1001/my mount", "fuse.gvfsd-fuse"),
        ])
        rc, _ = c.run_hook("pre", "hibernate", extra_env={"FUSE_FAIL_FM3": "1"})
        assert rc == 0, f"{c.name}: exited {rc}"
        lines = c.calls()
        assert "fusermount|-uz|/run/user/1000/gvfs" in lines, f"{c.name}: missing fallback: {lines}"
        assert "fusermount|-uz|/run/user/1001/my mount" in lines, f"{c.name}: missing fallback for spaced mount: {lines}"
        print(f"PASS {c.name}")
    finally:
        c.close()

    # 2. Both fusermount3 and fusermount fail on first mount -> must still unmount second and exit 0
    c = Case("pre-nonfatal-error")
    try:
        c.write_mounts([
            ("gvfsd-fuse", "/run/user/1000/stuck", "fuse.gvfsd-fuse"),
            ("gvfsd-fuse", "/run/user/1001/ok", "fuse.gvfsd-fuse"),
        ])
        rc, _ = c.run_hook("pre", "suspend", extra_env={"FUSE_FAIL_PATH": "/run/user/1000/stuck"})
        assert rc == 0, f"{c.name}: failed suspend on unmount error (rc={rc})"
        lines = c.calls()
        assert "fusermount3|-uz|/run/user/1001/ok" in lines, f"{c.name}: aborted before second mount: {lines}"
        print(f"PASS {c.name}")
    finally:
        c.close()


def test_post_nonblocking_and_active_sockets_only() -> None:
    c = Case("post-nonblocking")
    try:
        c.write_mounts([("gvfsd-fuse", "/run/user/1000/gvfs", "fuse.gvfsd-fuse")])
        u1000 = c.add_user_bus_socket("1000")
        u1001 = c.add_user_bus_socket("1001")
        # Inactive user dir (no bus) and bogus regular-file bus and non-numeric dir
        (c.run_user / "1002").mkdir()
        (c.run_user / "1003").mkdir()
        (c.run_user / "1003/bus").write_text("not-a-socket\n")
        (c.run_user / "notauid").mkdir()

        # Delay of 2.0s: hook MUST return immediately (< 1.0s), then restart runs in background!
        rc, elapsed = c.run_hook("post", "suspend", extra_env={"OMARCHY_POST_DELAY": "2.0"})
        assert rc == 0, f"{c.name}: exited {rc}"
        assert elapsed < 1.0, f"{c.name}: post hook blocked resume for {elapsed:.2f}s!"
        assert c.calls() == [], f"{c.name}: ran commands synchronously before delay: {c.calls()}"

        # Wait for background restart to fire
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and len(c.calls()) < 2:
            time.sleep(0.1)
        time.sleep(0.3)

        lines = c.calls()
        assert not any(l.startswith("fusermount") for l in lines), f"{c.name}: unmounted during post: {lines}"
        expected = {
            f"systemctl|user=#1000|dbus=unix:path={u1000}/bus|xdg={u1000}|args=--user restart gvfs-daemon.service",
            f"systemctl|user=#1001|dbus=unix:path={u1001}/bus|xdg={u1001}|args=--user restart gvfs-daemon.service",
        }
        assert set(lines) == expected, f"{c.name}: expected {expected}, got {set(lines)}"
        print(f"PASS {c.name} (returned in {elapsed:.3f}s)")
    finally:
        c.close()


def test_post_empty_run_user() -> None:
    c = Case("post-empty-run-user")
    try:
        c.write_mounts([])
        rc, elapsed = c.run_hook("post", "suspend", extra_env={"OMARCHY_POST_DELAY": "0.1"})
        assert rc == 0 and elapsed < 1.0
        time.sleep(0.3)
        assert c.calls() == [], f"{c.name}: unexpected calls on empty run-user: {c.calls()}"
        print(f"PASS {c.name}")
    finally:
        c.close()


def test_rl_mount_table_variations() -> None:
    rng = random.Random(4940)
    noise_types = ["ext4", "btrfs", "tmpfs", "fusectl", "fuse.portal", "fuse.sshfs", "fuse.lxcfs", "overlay"]
    names = ["gvfs", "gvfs share", "my\tfolder", "dir with  two spaces", "client demos"]
    for i in range(6):
        c = Case(f"rl-mounts-{i}")
        try:
            entries = []
            expected_gvfs = []
            for j in range(5):
                fstype = rng.choice(noise_types)
                mp = f"/mnt/noise-{j}/{rng.choice(names)}"
                entries.append((f"dev{j}", mp, fstype))
            for k in range(rng.randint(1, 3)):
                mp = f"/run/user/{1000 + k}/{rng.choice(names)}"
                entries.append(("gvfsd-fuse", mp, "fuse.gvfsd-fuse"))
                expected_gvfs.append(mp)
            rng.shuffle(entries)
            c.write_mounts(entries)

            fail_fm3 = "1" if i % 2 == 1 else "0"
            rc, _ = c.run_hook("pre", "suspend", extra_env={"FUSE_FAIL_FM3": fail_fm3})
            assert rc == 0
            lines = c.calls()
            tool = "fusermount" if fail_fm3 == "1" else "fusermount3"
            actual = [l.split("|", 2)[2] for l in lines if l.startswith(f"{tool}|-uz|")]
            assert sorted(actual) == sorted(expected_gvfs), (
                f"{c.name}: expected {sorted(expected_gvfs)}, got {sorted(actual)} (all={lines})"
            )
            print(f"PASS {c.name}")
        finally:
            c.close()


def main() -> None:
    assert Path(HOOK).is_file(), f"Missing {HOOK}"
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)

    test_pre_selective_unmount_and_octal_unescaping()
    test_pre_fallback_and_nonfatal_failure()
    test_post_nonblocking_and_active_sockets_only()
    test_post_empty_run_user()
    test_rl_mount_table_variations()
    print("all checks passed")


if __name__ == "__main__":
    main()
