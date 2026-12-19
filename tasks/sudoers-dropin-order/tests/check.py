#!/usr/bin/env python3
"""Behavioral verifier for the passwordless-sudo drop-in ordering task."""
from __future__ import annotations

import fnmatch
import grp
import os
import pwd
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

APP = Path("/app")
MOCK_COMMANDS = (
    "stat",
    "chown",
    "install",
    "rm",
    "mv",
    "systemd-run",
    "systemctl",
    "date",
    "getent",
    "sudo",
    "gum",
    "omarchy-shell",
)

MOCK = r'''#!/bin/bash
set -euo pipefail
name=${0##*/}
case "$name" in
  chown) exit 0 ;;
  systemd-run) exit 0 ;;
  systemctl)
    [[ "${1:-}" != "is-active" || "${TEST_INACTIVE_TIMER:-0}" != "1" ]]
    exit 0
    ;;
  date) exec /usr/bin/date "$@" ;;
  install)
    args=()
    while (($#)); do
      case "$1" in
        -o|-g|--owner|--group)
          if (($# >= 2)); then shift 2; else shift; fi
          ;;
        --owner=*|--group=*) shift ;;
        *) args+=("$1"); shift ;;
      esac
    done
    exec /usr/bin/install "${args[@]}"
    ;;
  rm) exec /usr/bin/rm "$@" ;;
  mv)
    [[ "${TEST_PUBLISH_FAIL:-0}" != "1" ]] || exit 1
    exec /usr/bin/mv "$@"
    ;;
  getent)
    printf '%s\n' "${TEST_PASSWD:-audituser:x:1000:1000:Test:/nonexistent:/bin/bash}"
    ;;
  sudo)
    if [[ "${1:-}" == "-n" && "${2:-}" == "-l" ]]; then
      printf '    Options: !authenticate\n'
    fi
    exit 0
    ;;
  gum) exit 1 ;;
  omarchy-shell) exit 0 ;;
  visudo) exit 0 ;;
  stat)
    path=${@: -1}
    owner=0
    mode=$(/usr/bin/stat -Lc '%a' -- "$path")
    [[ "$path" != "/tmp" ]] || mode=755
    case "${2:-}" in
      '%u') printf '%s\n' "$owner" ;;
      '%a') printf '%s\n' "$mode" ;;
      '%u %a') printf '%s %s\n' "$owner" "$mode" ;;
      *) exec /usr/bin/stat "$@" ;;
    esac
    ;;
  *) exec "/usr/bin/$name" "$@" ;;
esac
'''


class Failure(AssertionError):
    pass


def require(cond, msg):
    if not cond:
        raise Failure(msg)


def resolve_unprivileged_ids():
    try:
        uid = pwd.getpwnam("nobody").pw_uid
    except KeyError:
        uid = 65534
    try:
        gid = grp.getgrnam("nogroup").gr_gid
    except KeyError:
        try:
            gid = grp.getgrnam("nobody").gr_gid
        except KeyError:
            gid = 65534
    return uid, gid


def read_candidate(rel: str) -> str:
    parts = [part for part in rel.split("/") if part]
    require(bool(parts), "empty candidate artifact path")
    try:
        app_st = os.lstat(APP)
    except OSError as exc:
        raise Failure(f"cannot inspect candidate root {APP}: {exc}") from exc
    require(not stat.S_ISLNK(app_st.st_mode), f"refusing symlinked candidate root: {APP}")
    require(stat.S_ISDIR(app_st.st_mode), f"candidate root is not a directory: {APP}")
    current = APP
    last_st = None
    for index, part in enumerate(parts):
        current = current / part
        try:
            entry_st = os.lstat(current)
        except OSError as exc:
            raise Failure(f"cannot inspect candidate path {current}: {exc}") from exc
        require(not stat.S_ISLNK(entry_st.st_mode), f"refusing symlinked candidate path: {current}")
        if index == len(parts) - 1:
            require(stat.S_ISREG(entry_st.st_mode), f"candidate artifact is not a regular file: {current}")
            last_st = entry_st
        else:
            require(stat.S_ISDIR(entry_st.st_mode), f"candidate artifact parent is not a directory: {current}")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(current, flags)
    except OSError as exc:
        raise Failure(f"cannot safely open candidate artifact {current}: {exc}") from exc
    try:
        fd_st = os.fstat(fd)
        require(stat.S_ISREG(fd_st.st_mode), f"candidate artifact is no longer a regular file: {current}")
        require(
            fd_st.st_dev == last_st.st_dev and fd_st.st_ino == last_st.st_ino,
            f"candidate artifact changed while being read: {current}",
        )
        with os.fdopen(fd, "r", encoding="utf-8") as handle:
            fd = -1
            return handle.read()
    finally:
        if fd != -1:
            os.close(fd)


def main():
    nobody_uid, nogroup_gid = resolve_unprivileged_ids()
    script_src = read_candidate("bin/omarchy-sudo-passwordless")
    helper_src = read_candidate("bin/omarchy-security-functions")
    config_src = read_candidate("etc/tmpfiles.d/omarchy-nopasswd-sudo.conf")
    hook_src = read_candidate("default/libalpm/hooks/05-omarchy-passwordless-revoke.hook")

    with tempfile.TemporaryDirectory(prefix="omarchy-sudo-", dir="/tmp") as td:
        tmp = Path(td)
        os.chmod(tmp, 0o755)
        for rel in ("bin", "etc", "etc/sudoers.d", "etc/tmpfiles.d", "run", "run/lock", "var", "var/lib", "hooks"):
            d = tmp / rel
            d.mkdir(parents=True, exist_ok=True)
            os.chmod(d, 0o755)
        for rel in ("etc/sudoers.d", "run", "run/lock", "var/lib"):
            os.chown(tmp / rel, nobody_uid, nogroup_gid)

        mock = tmp / "bin" / "mock"
        mock.write_text(MOCK)
        mock.chmod(0o755)
        for name in (*MOCK_COMMANDS, "visudo"):
            os.symlink(mock, tmp / "bin" / name)

        def transform(text: str) -> str:
            for src, dst in (
                ("/etc/", f"{tmp}/etc/"),
                ("/var/lib", f"{tmp}/var/lib"),
                ("/run/", f"{tmp}/run/"),
                ("/usr/share/libalpm/hooks", f"{tmp}/hooks"),
            ):
                text = text.replace(src, dst)
            for cmd in MOCK_COMMANDS:
                text = text.replace(f"/usr/bin/{cmd}", str(tmp / "bin" / cmd))
            text = text.replace("/usr/sbin/visudo", str(tmp / "bin/visudo"))
            return text

        script = transform(script_src)
        helper = transform(helper_src)
        script_path = tmp / "omarchy-sudo-passwordless"
        helper_path = tmp / "omarchy-security-functions"
        script_path.write_text(script)
        helper_path.write_text(helper)
        script_path.chmod(0o755)
        helper_path.chmod(0o755)
        (tmp / "hooks/05-omarchy-passwordless-revoke.hook").write_text(hook_src)
        (tmp / "hooks/05-omarchy-passwordless-revoke.hook").chmod(0o644)
        (tmp / "etc/tmpfiles.d/omarchy-nopasswd-sudo.conf").write_text(
            config_src.replace("/etc/", f"{tmp}/etc/")
        )
        (tmp / "etc/tmpfiles.d/omarchy-nopasswd-sudo.conf").chmod(0o644)

        lines = script.splitlines(keepends=True)
        start = next((i for i, line in enumerate(lines) if line.strip() == "set -euo pipefail"), None)
        require(start is not None, "helper script no longer contains its function section marker")
        end = next(
            (i for i in range(start + 1, len(lines)) if re.match(r'^\s*case\s+"?\$\{1:-\}"?\s+in', lines[i])),
            None,
        )
        require(end is not None, "helper script dispatch marker not found")
        library = tmp / "functions.sh"
        library.write_text(
            f"source {helper_path}\n" + "".join(lines[start + 1 : end])
        )
        library.chmod(0o644)

        base_env = {
            "TEST_LIBRARY": str(library),
            "TEST_GRANT_ROOT": str(tmp),
            "TEST_EUID": "0",
            "SUDO_UID": "1000",
            "HOME": str(tmp),
            "PATH": f"{tmp}/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "LC_ALL": "C.UTF-8",
            "LANG": "C.UTF-8",
        }

        def run_lib(code: str, check: bool = True):
            proc = subprocess.run(
                ["/usr/bin/bash", "-euo", "pipefail", "-c", 'source "$TEST_LIBRARY"\n' + code],
                env=base_env,
                cwd="/tmp",
                text=True,
                capture_output=True,
                timeout=15,
                user=nobody_uid,
                group=nogroup_gid,
                extra_groups=[],
            )
            if check and proc.returncode != 0:
                raise Failure(f"library command failed ({proc.returncode}): {code}\nstdout:{proc.stdout}\nstderr:{proc.stderr}")
            return proc

        def reset_files():
            sudoers = tmp / "etc/sudoers.d"
            for entry in list(sudoers.iterdir()):
                if entry.is_symlink() or entry.is_file():
                    entry.unlink()
                elif entry.is_dir():
                    shutil.rmtree(entry)
            for p in (
                tmp / "run/omarchy-sudo-passwordless-package-removing",
                tmp / "run/lock/omarchy-sudo-passwordless.lock",
            ):
                if p.exists() or p.is_symlink():
                    p.unlink()
            quarantine = tmp / "var/lib/omarchy"
            if quarantine.exists():
                shutil.rmtree(quarantine)

        def write_rule(path: Path, content: str):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content)
            os.chmod(path, 0o440)
            os.chown(path, nobody_uid, nogroup_gid)

        def read_grant():
            proc = run_lib(
                'if read_grant 1000; then printf "%s|%s\\n" "$GRANT_NAME" "$GRANT_DEADLINE"; else exit $?; fi'
            )
            return proc.stdout.strip().split("|", 1)

        # Derive the generated names from the implementation so any safe prefix
        # is accepted, and verify ASCII ordering against a letter-prefixed file.
        out = run_lib('printf "%s\\n" "$(rule_file 1000)" "$(rule_file 1000 permanent)"').stdout.splitlines()
        require(len(out) == 2 and all(out), f"rule_file did not return two names: {out!r}")
        new_timed, new_perm = Path(out[0]), Path(out[1])
        require(new_timed != new_perm, "temporary and permanent rule paths collide")
        legacy_timed = tmp / "etc/sudoers.d/99-omarchy-nopasswd-1000"
        legacy_perm = tmp / "etc/sudoers.d/99-omarchy-permanent-nopasswd-1000"
        for path in (new_timed, new_perm):
            name = path.name
            require(
                sorted([b"allow-users-in-wheel", name.encode()])[-1] == name.encode(),
                f"generated drop-in {name!r} does not sort after allow-users-in-wheel in ASCII order",
            )
            require(path != legacy_timed and path != legacy_perm, "unexpected legacy path generated")

        # The boot cleanup config must cover the generated transient namespace
        # and the legacy 99- transient namespace, without matching other files.
        active = [
            line.strip()
            for line in config_src.splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        ]
        require(active and all(line.startswith("r! ") for line in active), "tmpfiles config has unexpected active lines")
        patterns = [line[3:].strip() for line in active]
        for candidate in (
            "/etc/sudoers.d/" + new_timed.name,
            "/etc/sudoers.d/99-omarchy-nopasswd-1000",
        ):
            require(
                any(fnmatch.fnmatch(candidate, pat) for pat in patterns),
                f"tmpfiles config does not cover {candidate}; active={active!r}",
            )
        require(
            not any(fnmatch.fnmatch("/etc/sudoers.d/unrelated", pat) for pat in patterns),
            "tmpfiles config matches unrelated sudoers drop-ins",
        )

        # Existing boot-cleanup verifier must accept the repaired config with
        # the real package hook fixture.
        reset_files()
        run_lib("verify_boot_cleanup")

        # Fresh timed enable writes the new namespace and valid deadline rule.
        reset_files()
        run_lib("enable_locked 1000 15")
        require(new_timed.exists(), "fresh timed enable did not create the generated rule")
        require(not legacy_timed.exists(), "fresh timed enable unexpectedly created a legacy rule")
        rule_stat = new_timed.stat()
        mode = stat.S_IMODE(rule_stat.st_mode)
        require(
            mode == 0o440 and rule_stat.st_uid == nobody_uid,
            f"wrong rule ownership/mode: uid={rule_stat.st_uid} mode={oct(mode)}",
        )
        content = new_timed.read_text()
        require(
            re.fullmatch(r"audituser ALL=\(ALL\) NOTAFTER=\d{14}Z NOPASSWD: ALL\n", content) is not None,
            f"unexpected timed rule content: {content!r}",
        )
        name, deadline = read_grant()
        require(name == "audituser" and re.fullmatch(r"\d{14}Z", deadline), f"read_grant timed state wrong: {name!r} {deadline!r}")
        run_lib("cleanup_uid_locked 1000")
        require(not new_timed.exists() and not legacy_timed.exists(), "cleanup_uid_locked left timed rules behind")

        # Fresh permanent enable has no deadline and is readable/removable.
        reset_files()
        run_lib("enable_locked 1000 permanent")
        require(new_perm.exists() and not legacy_perm.exists(), "fresh permanent enable did not use new namespace only")
        require(new_perm.read_text() == "audituser ALL=(ALL) NOPASSWD: ALL\n", "unexpected permanent rule content")
        name, deadline = read_grant()
        require(name == "audituser" and deadline == "", f"read_grant permanent state wrong: {name!r} {deadline!r}")
        run_lib("cleanup_uid_locked 1000")
        require(not new_perm.exists() and not legacy_perm.exists(), "cleanup_uid_locked left permanent rule behind")

        # Legacy 99- timed and permanent grants remain inspectable and revocable.
        reset_files()
        write_rule(legacy_perm, "audituser ALL=(ALL) NOPASSWD: ALL\n")
        name, deadline = read_grant()
        require(name == "audituser" and deadline == "", "legacy permanent grant was not readable")
        run_lib("cleanup_uid_locked 1000")
        require(not legacy_perm.exists(), "cleanup_uid_locked did not remove legacy permanent grant")

        write_rule(legacy_timed, "audituser ALL=(ALL) NOTAFTER=20991231235959Z NOPASSWD: ALL\n")
        name, deadline = read_grant()
        require(name == "audituser" and deadline == "20991231235959Z", "legacy timed grant was not readable")
        run_lib("cleanup_uid_locked 1000")
        require(not legacy_timed.exists(), "cleanup_uid_locked did not remove legacy timed grant")

        # Enabling with an existing legacy grant migrates/publishes the new
        # namespace and removes the legacy file; disabling removes both.
        reset_files()
        write_rule(legacy_timed, "audituser ALL=(ALL) NOTAFTER=20991231235959Z NOPASSWD: ALL\n")
        run_lib("enable_locked 1000 15")
        require(new_timed.exists(), "enable over legacy did not publish new timed rule")
        require(not legacy_timed.exists(), "enable over legacy left stale legacy timed rule")
        write_rule(legacy_perm, "audituser ALL=(ALL) NOPASSWD: ALL\n")
        run_lib("cleanup_uid_locked 1000")
        require(not new_timed.exists() and not legacy_perm.exists(), "disable left a generated or legacy rule")

        # Package-removal cleanup removes both namespaces and leaves blocker.
        reset_files()
        write_rule(new_timed, "audituser ALL=(ALL) NOTAFTER=20991231235959Z NOPASSWD: ALL\n")
        write_rule(legacy_timed, "audituser ALL=(ALL) NOTAFTER=20991231235959Z NOPASSWD: ALL\n")
        run_lib("package_removing_locked")
        blocker = tmp / "run/omarchy-sudo-passwordless-package-removing"
        require(blocker.exists(), "package removal did not create its blocker")
        require(not new_timed.exists() and not legacy_timed.exists(), "package removal left generated rules behind")

        # Cleanup-all removes both namespaces but preserves unrelated admin policy.
        reset_files()
        unrelated = tmp / "etc/sudoers.d/unrelated"
        write_rule(unrelated, "%admin ALL=(ALL) ALL\n")
        write_rule(new_timed, "audituser ALL=(ALL) NOTAFTER=20991231235959Z NOPASSWD: ALL\n")
        write_rule(legacy_timed, "audituser ALL=(ALL) NOTAFTER=20991231235959Z NOPASSWD: ALL\n")
        run_lib("cleanup_all_locked")
        require(unrelated.exists() and unrelated.read_text() == "%admin ALL=(ALL) ALL\n", "unrelated admin policy was removed")
        require(not new_timed.exists() and not legacy_timed.exists(), "cleanup_all_locked left generated rules behind")

        # Symlink and absent-status safety behavior is preserved.
        reset_files()
        os.symlink(unrelated, new_timed)
        proc = run_lib("read_grant 1000", check=False)
        require(proc.returncode == 2, f"symlink grant was not rejected with status 2: rc={proc.returncode}")
        require(new_timed.is_symlink(), "read_grant removed a symlink")
        new_timed.unlink()
        unrelated.unlink(missing_ok=True)
        proc = run_lib("read_grant 1000", check=False)
        require(proc.returncode == 3, f"absent grant should return status 3: rc={proc.returncode}")

        print("sudoers-dropin-order: all checks passed")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - verifier must turn any failure into reward 0
        print(f"FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1)
