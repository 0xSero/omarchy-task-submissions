"""Behavioral checks for omarchy-setup-hostname browser profile locks."""

import os
import stat
import subprocess
import tempfile
from pathlib import Path

ARTIFACT = Path("/app/bin/omarchy-setup-hostname")


def write_exec(path: Path, body: str) -> None:
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class Sandbox:
    def __init__(self, hostname="my-box", xdg=None):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.home = self.root / "home"
        self.bindir = self.root / "bin"
        self.hostname_file = self.root / "hostname"
        self.home.mkdir()
        self.bindir.mkdir()
        self.hostname_file.write_text(hostname + "\n")
        if xdg is None:
            self.config = self.home / ".config"
            self.xdg = None
        else:
            self.config = Path(xdg)
            self.xdg = self.config
        self.config.mkdir(parents=True, exist_ok=True)

        write_exec(
            self.bindir / "uname",
            "#!/bin/bash\ncat '%s'\n" % self.hostname_file,
        )
        write_exec(
            self.bindir / "sudo",
            "#!/bin/bash\necho \"$3\" > '%s'\n" % self.hostname_file,
        )
        write_exec(
            self.bindir / "omarchy-i18n",
            "#!/bin/bash\nprintf '%s\\n' \"${1:-}\"\n",
        )
        write_exec(
            self.bindir / "gum",
            "#!/bin/bash\ncat '%s'\n" % self.hostname_file,
        )

    def close(self):
        self.tmp.cleanup()

    def hostname(self):
        return self.hostname_file.read_text().strip()

    def mkdir_profile(self, rel):
        path = self.config / rel
        path.mkdir(parents=True, exist_ok=True)
        return path

    def symlink_lock(self, rel, target):
        profile = self.mkdir_profile(rel)
        lock = profile / "SingletonLock"
        if lock.exists() or lock.is_symlink():
            lock.unlink()
        lock.symlink_to(target)
        return lock

    def file_lock(self, rel, contents):
        profile = self.mkdir_profile(rel)
        lock = profile / "SingletonLock"
        lock.write_text(contents)
        return lock

    def lock_target(self, rel):
        lock = self.config / rel / "SingletonLock"
        assert lock.is_symlink(), f"{rel} SingletonLock should stay a symlink"
        return os.readlink(lock)

    def env(self):
        env = os.environ.copy()
        env["HOME"] = str(self.home)
        env["PATH"] = str(self.bindir) + os.pathsep + env.get("PATH", "")
        if self.xdg is None:
            env.pop("XDG_CONFIG_HOME", None)
        else:
            env["XDG_CONFIG_HOME"] = str(self.xdg)
        return env

    def run(self, *args, check=False):
        assert ARTIFACT.is_file(), "missing artifact /app/bin/omarchy-setup-hostname"
        os.chmod(ARTIFACT, os.stat(ARTIFACT).st_mode | stat.S_IXUSR)
        return subprocess.run(
            [str(ARTIFACT), *args],
            env=self.env(),
            cwd=str(self.home),
            capture_output=True,
            text=True,
            check=check,
        )


def seed_standard(box: Sandbox):
    box.symlink_lock("chromium", "my-box-4242")
    box.symlink_lock("BraveSoftware/Brave-Browser", "my-box-77")
    box.symlink_lock("google-chrome", "my-box-2-9")
    box.symlink_lock("microsoft-edge", "other-host-4242")
    box.file_lock("vivaldi", "my-box-4242")
    box.mkdir_profile("opera")
    box.symlink_lock("Vendor/Product/Channel", "my-box-111")


def snapshot_locks(box: Sandbox):
    profiles = [
        "chromium",
        "BraveSoftware/Brave-Browser",
        "google-chrome",
        "microsoft-edge",
        "vivaldi",
        "opera",
        "Vendor/Product/Channel",
    ]
    state = {}
    for rel in profiles:
        lock = box.config / rel / "SingletonLock"
        if lock.is_symlink():
            state[rel] = ("link", os.readlink(lock))
        elif lock.is_file():
            state[rel] = ("file", lock.read_text())
        elif lock.exists():
            state[rel] = ("other", None)
        else:
            state[rel] = ("missing", None)
    return state


def test_rename_repoints_only_matching_locks():
    box = Sandbox("my-box")
    try:
        seed_standard(box)
        result = box.run("my-box-2")
        assert result.returncode == 0, result.stderr
        assert box.hostname() == "my-box-2"
        assert box.lock_target("chromium") == "my-box-2-4242"
        assert box.lock_target("BraveSoftware/Brave-Browser") == "my-box-2-77"
        assert box.lock_target("google-chrome") == "my-box-2-9"
        assert box.lock_target("microsoft-edge") == "other-host-4242"
        vivaldi = box.config / "vivaldi" / "SingletonLock"
        assert vivaldi.is_file() and not vivaldi.is_symlink()
        assert vivaldi.read_text() == "my-box-4242"
        assert not (box.config / "opera" / "SingletonLock").exists()
        # Locks nested deeper than two levels are outside the browser profile layout.
        assert box.lock_target("Vendor/Product/Channel") == "my-box-111"
    finally:
        box.close()


def test_second_rename_follows_current_host():
    box = Sandbox("my-box")
    try:
        seed_standard(box)
        first = box.run("my-box-2")
        assert first.returncode == 0, first.stderr
        second = box.run("studio")
        assert second.returncode == 0, second.stderr
        assert box.hostname() == "studio"
        assert box.lock_target("chromium") == "studio-4242"
        assert box.lock_target("BraveSoftware/Brave-Browser") == "studio-77"
        # After the first rename, my-box-2-9 is a valid lock for host my-box-2.
        assert box.lock_target("google-chrome") == "studio-9"
        assert box.lock_target("microsoft-edge") == "other-host-4242"
        vivaldi = box.config / "vivaldi" / "SingletonLock"
        assert vivaldi.is_file() and not vivaldi.is_symlink()
        assert vivaldi.read_text() == "my-box-4242"
    finally:
        box.close()


def test_invalid_hostname_changes_nothing():
    box = Sandbox("my-box")
    try:
        seed_standard(box)
        before_host = box.hostname()
        before_locks = snapshot_locks(box)
        result = box.run("bad_name")
        assert result.returncode == 1, (result.returncode, result.stderr, result.stdout)
        assert box.hostname() == before_host
        assert snapshot_locks(box) == before_locks
        spaced = box.run("has space")
        assert spaced.returncode == 1
        assert box.hostname() == before_host
        assert snapshot_locks(box) == before_locks
    finally:
        box.close()


def test_xdg_config_home_is_honored():
    root_holder = tempfile.TemporaryDirectory()
    try:
        xdg = Path(root_holder.name) / "xdg-config"
        box = Sandbox("my-box", xdg=xdg)
        try:
            decoy_home_config = box.home / ".config" / "chromium"
            decoy_home_config.mkdir(parents=True)
            decoy = decoy_home_config / "SingletonLock"
            decoy.symlink_to("my-box-4242")

            box.symlink_lock("chromium", "my-box-99")
            box.symlink_lock("BraveSoftware/Brave-Browser", "my-box-12")
            result = box.run("workshop")
            assert result.returncode == 0, result.stderr
            assert box.hostname() == "workshop"
            assert box.lock_target("chromium") == "workshop-99"
            assert box.lock_target("BraveSoftware/Brave-Browser") == "workshop-12"
            assert decoy.is_symlink()
            assert os.readlink(decoy) == "my-box-4242"
        finally:
            box.close()
    finally:
        root_holder.cleanup()


def test_help_still_works():
    box = Sandbox("my-box")
    try:
        result = box.run("-h")
        assert result.returncode == 0, result.stderr
        assert "Usage:" in result.stdout
        assert box.hostname() == "my-box"
    finally:
        box.close()


def main():
    test_rename_repoints_only_matching_locks()
    test_second_rename_follows_current_host()
    test_invalid_hostname_changes_nothing()
    test_xdg_config_home_is_honored()
    test_help_still_works()


if __name__ == "__main__":
    main()
