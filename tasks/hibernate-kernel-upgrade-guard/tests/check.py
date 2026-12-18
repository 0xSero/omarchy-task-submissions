#!/usr/bin/env python3
"""Behavioral verifier for the kernel-upgrade hibernation guard task."""
from __future__ import annotations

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
GUARD = "/usr/bin/omarchy-hibernation-kernel-guard"
HOOK = "90-omarchy-hibernation-kernel.hook"


class Failure(AssertionError):
    pass


def require(cond, msg):
    if not cond:
        raise Failure(msg)


def resolve_nobody_ids():
    try:
        uid = pwd.getpwnam("nobody").pw_uid
    except KeyError:
        uid = 65534
    gid = None
    for name in ("nogroup", "nobody"):
        try:
            gid = grp.getgrnam(name).gr_gid
            break
        except KeyError:
            continue
    if gid is None:
        gid = 65534
    return uid, gid


NOBODY_UID, NOGROUP_GID = resolve_nobody_ids()


def read_fd_bytes(fd: int) -> bytes:
    chunks = []
    while True:
        chunk = os.read(fd, 65536)
        if not chunk:
            break
        chunks.append(chunk)
    return b"".join(chunks)


def read_nofollow_bytes(path: Path) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        return read_fd_bytes(fd)
    finally:
        os.close(fd)


def require_regular_nofollow(path: Path, label: str) -> None:
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        raise Failure(f"missing required artifact: {label} ({path})")
    require(not stat.S_ISLNK(st.st_mode), f"refusing symlinked path: {label} ({path})")
    require(stat.S_ISREG(st.st_mode), f"missing required artifact (not a regular file): {label} ({path})")


def read_output_regular(path: Path, label: str) -> str:
    require_regular_nofollow(path, label)
    return read_nofollow_bytes(path).decode("utf-8")


def read_artifact(rel: str, label: str) -> str:
    rel_path = Path(rel)
    require(not rel_path.is_absolute() and ".." not in rel_path.parts, f"invalid artifact path: {rel}")
    try:
        app_st = os.lstat(APP)
    except FileNotFoundError:
        raise Failure(f"missing app directory: {APP}")
    require(not stat.S_ISLNK(app_st.st_mode), f"refusing symlinked app directory: {APP}")
    require(stat.S_ISDIR(app_st.st_mode), f"app path is not a directory: {APP}")

    current = APP
    parts = rel_path.parts
    for idx, part in enumerate(parts):
        current = current / part
        try:
            st = os.lstat(current)
        except FileNotFoundError:
            raise Failure(f"missing required artifact: {label} ({current})")
        if idx < len(parts) - 1:
            require(not stat.S_ISLNK(st.st_mode), f"refusing symlinked artifact path component: {current}")
            require(stat.S_ISDIR(st.st_mode), f"artifact path component is not a directory: {current}")
        else:
            require(not stat.S_ISLNK(st.st_mode), f"refusing symlinked artifact: {label} ({current})")
            require(stat.S_ISREG(st.st_mode), f"missing required artifact (not a regular file): {label} ({current})")
    try:
        return read_nofollow_bytes(current).decode("utf-8")
    except OSError as exc:
        raise Failure(f"could not read required artifact {label}: {exc}")


def stage_optional_artifact(rel: str, dest: Path, mode: int) -> None:
    rel_path = Path(rel)
    app_st = os.lstat(APP)
    require(not stat.S_ISLNK(app_st.st_mode), f"refusing symlinked app directory: {APP}")
    require(stat.S_ISDIR(app_st.st_mode), f"app path is not a directory: {APP}")
    current = APP
    parts = rel_path.parts
    for idx, part in enumerate(parts):
        current = current / part
        try:
            st = os.lstat(current)
        except FileNotFoundError:
            return
        if idx < len(parts) - 1:
            require(not stat.S_ISLNK(st.st_mode), f"refusing symlinked path component: {current}")
            require(stat.S_ISDIR(st.st_mode), f"path component is not a directory: {current}")
        else:
            require(not stat.S_ISLNK(st.st_mode), f"refusing symlinked fixture: {current}")
            require(stat.S_ISREG(st.st_mode), f"fixture is not a regular file: {current}")
    data = read_nofollow_bytes(current)
    dest.write_bytes(data)
    os.chmod(dest, mode)


def set_nobody_owner(path: Path) -> None:
    os.chown(path, NOBODY_UID, NOGROUP_GID)


def mkdir_root_dir(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, 0o755)


def remove_entry(path: Path) -> None:
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return
    if stat.S_ISDIR(st.st_mode) and not stat.S_ISLNK(st.st_mode):
        shutil.rmtree(path)
    else:
        os.unlink(path)


def reset_nobody_dir(path: Path) -> None:
    remove_entry(path)
    mkdir_root_dir(path)
    set_nobody_owner(path)


def path_present(path: Path) -> bool:
    return os.path.lexists(path)


def write_fixture(path: Path, text: str, *, owner_nobody: bool = False, mode: int = 0o644) -> None:
    remove_entry(path)
    path.write_text(text)
    os.chmod(path, mode)
    if owner_nobody:
        set_nobody_owner(path)


def main():
    artifacts = [
        ("bin/omarchy-hibernation-available", "hibernation available", 0o755),
        ("bin/omarchy-hibernation-setup", "hibernation setup", 0o755),
        ("bin/omarchy-hibernation-remove", "hibernation remove", 0o755),
        ("bin/omarchy-hibernation-kernel-guard", "kernel guard", 0o755),
        ("default/libalpm/hooks/" + HOOK, "pacman hook", 0o644),
        ("migrations/1797565506.sh", "migration", 0o755),
    ]
    sources = {}
    for rel, label, _mode in artifacts:
        sources[rel] = read_artifact(rel, label)
    avail_src = sources["bin/omarchy-hibernation-available"]
    setup_src = sources["bin/omarchy-hibernation-setup"]
    remove_src = sources["bin/omarchy-hibernation-remove"]
    guard_src = sources["bin/omarchy-hibernation-kernel-guard"]
    hook_text = sources["default/libalpm/hooks/" + HOOK]
    migration_src = sources["migrations/1797565506.sh"]
    uname_r = os.uname().release
    builtin_rel = f"usr/lib/modules/{uname_r}/modules.builtin"

    with tempfile.TemporaryDirectory(prefix="omarchy-hiber-", dir="/tmp") as td:
        tmp = Path(td)
        os.chmod(tmp, 0o1777)

        staged_app = tmp / "app"
        for rel in (
            "",
            "bin",
            "default",
            "default/libalpm",
            "default/libalpm/hooks",
            "default/systemd",
            "default/systemd/system-sleep",
            "migrations",
        ):
            mkdir_root_dir(staged_app / rel)
        for rel, _label, mode in artifacts:
            dest = staged_app / rel
            dest.write_text(sources[rel], encoding="utf-8")
            os.chmod(dest, mode)
        stage_optional_artifact(
            "default/systemd/system-sleep/keyboard-backlight",
            staged_app / "default/systemd/system-sleep/keyboard-backlight",
            0o755,
        )

        for rel in (
            "bin",
            "sys",
            "usr",
            "usr/lib",
            "usr/lib/modules",
            "pacman.d",
            "cmdline.d",
            "sleep-policy",
            "system-sleep",
            "systemd",
            "systemd/system",
            "var-lib",
            "mkinitcpio.conf.d",
            "home",
        ):
            mkdir_root_dir(tmp / rel)

        for rel in ("sleep-policy", "system-sleep", "var-lib", "mkinitcpio.conf.d", "home"):
            set_nobody_owner(tmp / rel)

        stubs = {
            "systemd-detect-virt": '#!/bin/bash\nexit "${DETECT_VIRT_STATUS:-1}"\n',
            "pacman": '#!/bin/bash\nexit "${PACMAN_STATUS:-0}"\n',
            "omarchy-hw-aarch64-apple": "#!/bin/bash\nexit 1\n",
            "omarchy-hw-aarch64": "#!/bin/bash\nexit 1\n",
            "omarchy-sleep-disabled": "#!/bin/bash\nexit 1\n",
            "omarchy-boot-backend": "#!/bin/bash\necho limine\n",
            "gum": "#!/bin/bash\nexit 0\n",
            "swaplabel": "#!/bin/bash\nexit 0\n",
            "swapoff": "#!/bin/bash\nexit 0\n",
            "systemctl": "#!/bin/bash\nexit 0\n",
            "swapon": '''#!/bin/bash
if [[ ${1:-} == --show ]]; then
  echo "${SWAP_FILE_PATH:-/nonexistent}"
fi
exit 0
''',
            "btrfs": '''#!/bin/bash
if [[ ${1:-} == inspect-internal ]]; then
  echo 4242
fi
exit 0
''',
            "findmnt": '''#!/bin/bash
all="$*"
if [[ "$all" == *UUID* ]]; then echo "0f3c5a1e-7d2b-4c8e-9a61-2b7e4d9c1f08"; else echo "/dev/nvme0n1p2"; fi
exit 0
''',
            "omarchy-boot-cmdline": '''#!/bin/bash
set -euo pipefail
echo "cmdline:$*" >> "${CMDLINE_LOG:-/dev/null}"
cmd=${1:-}; key=${2:-}
case "$cmd" in
  get)
    case "$key" in
      resume) printf '%s\n' "${CMDLINE_RESUME:-}" ;;
      rtc-alarm) printf '%s\n' "${CMDLINE_RTC:-}" ;;
    esac
    ;;
  set) exit 0 ;;
  unset)
    if [[ "${UNSET_FAIL:-0}" == "1" ]]; then exit 1; fi
    ;;
esac
exit 0
''',
            "omarchy-boot-rebuild": '''#!/bin/bash
echo "rebuild:$*" >> "${REBUILD_LOG:-/dev/null}"
exit "${REBUILD_FAIL:-0}"
''',
            "sudo": '''#!/bin/bash
set -euo pipefail
if [[ "${1:-}" == */install ]]; then
  args=()
  while (($#)); do
    case "$1" in
      -o|-g) shift 2 ;;
      *) args+=("$1"); shift ;;
    esac
  done
  set -- "${args[@]}"
fi
exec "$@"
''',
        }
        for name, body in stubs.items():
            p = tmp / "bin" / name
            p.write_text(body)
            p.chmod(0o755)

        def transform(text: str, *, guard: bool = False) -> str:
            replacements = [
                ("/run/systemd/sleep.conf.d", str(tmp / "sleep-policy")),
                ("/sys/power/", f"{tmp}/sys/"),
                ("/etc/mkinitcpio.conf.d", str(tmp / "mkinitcpio.conf.d")),
                (GUARD, str(tmp / "bin/omarchy-hibernation-kernel-guard")),
                ("/etc/pacman.d", str(tmp / "pacman.d")),
                ("/etc/fstab", str(tmp / "fstab")),
                ("/swap/swapfile", str(tmp / "swapfile")),
                ("/usr/lib/systemd/system-sleep", str(tmp / "system-sleep")),
                ("/etc/systemd/system", str(tmp / "systemd")),
                ("/var/lib/omarchy", str(tmp / "var-lib")),
            ]
            for old, new in replacements:
                text = text.replace(old, new)
            if guard:
                text = text.replace("/$builtin", f"{tmp}/$builtin")
            return text

        guard_path = tmp / "bin/omarchy-hibernation-kernel-guard"
        guard_path.write_text(transform(guard_src, guard=True))
        guard_path.chmod(0o755)
        setup_path = tmp / "setup"
        setup_path.write_text(transform(setup_src))
        setup_path.chmod(0o755)
        remove_path = tmp / "remove"
        remove_path.write_text(transform(remove_src))
        remove_path.chmod(0o755)
        migration_path = tmp / "migration"
        migration_path.write_text(transform(migration_src))
        migration_path.chmod(0o755)

        home_dir = tmp / "home"

        def clean_env(**extra):
            env = {
                "PATH": f"{tmp}/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                "HOME": str(home_dir),
                "LC_ALL": "C.UTF-8",
            }
            env.update(extra)
            return env

        def base_env(**extra):
            env = clean_env(
                OMARCHY_PATH=str(staged_app),
                SWAP_FILE_PATH=str(tmp / "swapfile"),
                DETECT_VIRT_STATUS="1",
                PACMAN_STATUS="0",
                CMDLINE_LOG=str(tmp / "cmdline.log"),
                REBUILD_LOG=str(tmp / "rebuild.log"),
                CMDLINE_RESUME="",
                CMDLINE_RTC="",
                UNSET_FAIL="0",
                REBUILD_FAIL="0",
            )
            env.update(extra)
            return env

        def run(cmd, env=None, input_text=None, timeout=15):
            return subprocess.run(
                cmd,
                env=env or base_env(),
                input=input_text,
                text=True,
                capture_output=True,
                timeout=timeout,
                user=NOBODY_UID,
                group=NOGROUP_GID,
                extra_groups=[],
            )

        def reset_machine(*, resume_configured=False, swapfile=True):
            for rel in ("pacman.d/hooks", "sleep-policy", "systemd/system", "var-lib", "mkinitcpio.conf.d"):
                reset_nobody_dir(tmp / rel)
            for rel in ("cmdline.log", "rebuild.log", "swapfile", "fstab"):
                remove_entry(tmp / rel)
            write_fixture(tmp / "fstab", "", owner_nobody=True)
            if swapfile:
                write_fixture(tmp / "swapfile", "", owner_nobody=True)
            resume_conf = tmp / "mkinitcpio.conf.d/omarchy_resume.conf"
            if resume_configured:
                write_fixture(resume_conf, "HOOKS+=(resume)\n", owner_nobody=True)
            write_fixture(tmp / "sys/state", "freeze mem disk\n")
            write_fixture(tmp / "sys/image_size", "6871947673\n")
            builtin = tmp / builtin_rel
            mkdir_root_dir(builtin.parent)
            remove_entry(builtin)
            builtin.touch()
            os.chmod(builtin, 0o644)

        def policy_files():
            d = tmp / "sleep-policy"
            require(d.is_dir() and not d.is_symlink(), "sleep policy directory is missing or invalid")
            files = []
            for p in sorted(d.iterdir(), key=lambda item: item.name):
                if p.name.startswith("."):
                    continue
                st = os.lstat(p)
                require(not stat.S_ISLNK(st.st_mode), f"policy entry {p.name} is a symlink")
                require(stat.S_ISREG(st.st_mode), f"policy entry {p.name} is not a regular file")
                files.append(p)
            return files

        def clean_policy():
            reset_nobody_dir(tmp / "sleep-policy")

        def check_policy_model():
            files = policy_files()
            require(bool(files), "kernel guard did not write a sleep policy drop-in")
            text = "\n".join(read_output_regular(p, "sleep policy drop-in") for p in files)
            lines = [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith(("#", ";"))]

            def value(key):
                pat = re.compile(rf"^{re.escape(key)}\s*=\s*(\S+)\s*$", re.I)
                for line in lines:
                    m = pat.match(line)
                    if m:
                        return m.group(1).lower()
                return None

            for key in ("AllowHibernation", "AllowHybridSleep", "AllowSuspendThenHibernate"):
                require(value(key) == "no", f"pause policy missing {key}=no: {text!r}")
            require(value("AllowSuspend") != "no", f"pause policy must not disable ordinary Suspend: {text!r}")
            for p in files:
                st = os.lstat(p)
                require(not stat.S_ISLNK(st.st_mode), f"policy {p.name} is a symlink")
                require(stat.S_ISREG(st.st_mode), f"policy {p.name} is not a regular file")
                require(stat.S_IMODE(st.st_mode) == 0o644, f"policy {p.name} mode is not 0644")
                require(st.st_uid == NOBODY_UID, f"policy {p.name} is not owned by candidate uid {NOBODY_UID}")
            return files

        def run_guard(args=(), input_text="", env_extra=None):
            return run([str(guard_path), *args], env=base_env(**(env_extra or {})), input_text=input_text)

        def create_pause_via_guard(**env_extra):
            clean_policy()
            extra = {"DETECT_VIRT_STATUS": "1", "PACMAN_STATUS": "0"}
            extra.update(env_extra)
            proc = run_guard(input_text=builtin_rel + "\n", env_extra=extra)
            require(proc.returncode == 0, f"guard failed while creating pause fixture: {proc.stderr}")
            files = check_policy_model()
            return files[0]

        # Hook contract.
        hook_lines = [ln.strip() for ln in hook_text.splitlines()]
        for expected in (
            "[Trigger]",
            "Operation = Upgrade",
            "Operation = Remove",
            "Type = Path",
            "Target = usr/lib/modules/*/modules.builtin",
            "[Action]",
            "When = PreTransaction",
            "Exec = /usr/bin/omarchy-hibernation-kernel-guard",
            "NeedsTargets",
            "AbortOnFail",
        ):
            require(expected in hook_lines, f"hook missing required line {expected!r}")

        # Availability probe: healthy, paused, and existing failure modes.
        reset_machine(resume_configured=True)
        write_fixture(
            tmp / "swaps",
            "Filename\tType\tSize\tUsed\tPriority\n"
            f"{tmp / 'swapfile'}\tfile\t62914556\t0\t0\n"
            "/dev/zram0\tpartition\t8388604\t0\t100\n",
        )
        pause_path = tmp / "sleep-policy/90-omarchy-kernel-upgrade.conf"

        def run_available():
            env = clean_env(
                OMARCHY_SYS_POWER_PATH=str(tmp / "sys"),
                OMARCHY_SWAPS_PATH=str(tmp / "swaps"),
                OMARCHY_RESUME_CONF_PATH=str(tmp / "mkinitcpio.conf.d/omarchy_resume.conf"),
                OMARCHY_HIBERNATION_PAUSE_FILE=str(pause_path),
                OMARCHY_HIBERNATION_SWAP_FILE=str(tmp / "swapfile"),
            )
            return run([str(staged_app / "bin/omarchy-hibernation-available")], env=env)

        clean_policy()
        require(run_available().returncode == 0, "hibernation should be available with valid resume/swap state")
        write_fixture(pause_path, "[Sleep]\nAllowHibernation=no\n")
        require(run_available().returncode != 0, "hibernation must be unavailable while pause policy exists")
        remove_entry(pause_path)
        require(run_available().returncode == 0, "hibernation should return after pause policy is removed")

        write_fixture(tmp / "sys/state", "freeze mem\n")
        require(run_available().returncode != 0, "hibernation must be unavailable without disk sleep state")
        write_fixture(tmp / "sys/state", "freeze mem disk\n")
        write_fixture(
            tmp / "swaps",
            "Filename\tType\tSize\tUsed\tPriority\n/dev/zram0\tpartition\t8388604\t0\t100\n",
        )
        require(run_available().returncode != 0, "hibernation must be unavailable with only zram swap")
        write_fixture(
            tmp / "swaps",
            "Filename\tType\tSize\tUsed\tPriority\n"
            f"{tmp / 'swapfile'}\tfile\t1024\t0\t0\n",
        )
        require(run_available().returncode != 0, "hibernation must be unavailable when swap is smaller than image")
        write_fixture(
            tmp / "swaps",
            "Filename\tType\tSize\tUsed\tPriority\n"
            f"{tmp / 'swapfile'}\tfile\t62914556\t0\t0\n",
        )
        resume_conf = tmp / "mkinitcpio.conf.d/omarchy_resume.conf"
        remove_entry(resume_conf)
        require(run_available().returncode != 0, "hibernation must be unavailable without resume configuration")
        write_fixture(resume_conf, "HOOKS+=(resume)\n", owner_nobody=True)

        # Guard trigger/target behavior.
        clean_policy()
        proc = run_guard(input_text="usr/lib/modules/0.0.0-other/modules.builtin\n")
        require(proc.returncode == 0, "guard failed on unrelated module target")
        require(not policy_files(), "guard paused hibernation for an unrelated kernel target")

        clean_policy()
        proc = run_guard(input_text=builtin_rel + "\n", env_extra={"PACMAN_STATUS": "0"})
        require(proc.returncode == 0, f"guard failed on running kernel target: {proc.stderr}")
        files = check_policy_model()
        require(len(files) >= 1, "guard did not create pause policy for running kernel")

        clean_policy()
        proc = run_guard(args=("--check-installed",), env_extra={"PACMAN_STATUS": "0"})
        require(proc.returncode == 0, f"guard --check-installed failed with owned builtin: {proc.stderr}")
        require(not policy_files(), "guard --check-installed paused even though running kernel file is package-owned")

        clean_policy()
        proc = run_guard(args=("--check-installed",), env_extra={"PACMAN_STATUS": "1"})
        require(proc.returncode == 0, f"guard --check-installed failed with replaced kernel: {proc.stderr}")
        check_policy_model()

        clean_policy()
        builtin = tmp / builtin_rel
        saved_builtin = builtin.read_bytes()
        remove_entry(builtin)
        proc = run_guard(args=("--check-installed",), env_extra={"PACMAN_STATUS": "0"})
        require(proc.returncode == 0, "guard --check-installed failed when running module path was absent")
        check_policy_model()
        builtin.write_bytes(saved_builtin)
        os.chmod(builtin, 0o644)

        clean_policy()
        proc = run_guard(input_text=builtin_rel + "\n", env_extra={"DETECT_VIRT_STATUS": "0"})
        require(proc.returncode == 0 and not policy_files(), "guard must skip pausing inside chroot")

        clean_policy()
        proc = run_guard(args=("--invalid-option",))
        require(proc.returncode == 2 and not policy_files(), "guard invalid argument must exit 2 without pausing")

        # Setup already-configured branch installs hook and runs --check-installed.
        reset_machine(resume_configured=True)
        clean_policy()
        proc = run([str(setup_path), "--no-rebuild"], env=base_env(PACMAN_STATUS="1"))
        require(proc.returncode == 0, f"setup (configured) failed: {proc.stdout}\n{proc.stderr}")
        installed_hook = tmp / "pacman.d/hooks" / HOOK
        require_regular_nofollow(installed_hook, "installed pacman hook")
        installed_hook_text = read_output_regular(installed_hook, "installed pacman hook")
        require(installed_hook_text == hook_text, "installed hook differs from task hook artifact")
        check_policy_model()
        require("already set up" in proc.stdout, f"configured setup did not report already set up: {proc.stdout!r}")

        reset_machine(resume_configured=True)
        clean_policy()
        proc = run([str(setup_path), "--no-rebuild"], env=base_env(PACMAN_STATUS="0"))
        require(proc.returncode == 0, f"setup (configured, owned kernel) failed: {proc.stderr}")
        require(not policy_files(), "setup paused even though running kernel is package-owned")

        # Setup fresh branch also installs hook and invokes guard.
        reset_machine(resume_configured=False, swapfile=True)
        clean_policy()
        proc = run([str(setup_path), "--force", "--no-rebuild"], env=base_env(PACMAN_STATUS="1"))
        require(proc.returncode == 0, f"fresh setup failed: {proc.stdout}\n{proc.stderr}")
        require_regular_nofollow(installed_hook, "installed pacman hook")
        check_policy_model()
        require_regular_nofollow(tmp / "mkinitcpio.conf.d/omarchy_resume.conf", "resume config")

        # Remove behavior: not configured, hook/pause-only, teardown failure, success.
        reset_machine(resume_configured=False, swapfile=False)
        clean_policy()
        proc = run([str(remove_path)])
        require(proc.returncode == 0 and "Hibernation is not set up" in proc.stdout, f"expected not-set-up message: {proc.stdout}")

        reset_machine(resume_configured=False, swapfile=False)
        clean_policy()
        (tmp / "pacman.d/hooks").mkdir(parents=True, exist_ok=True)
        (tmp / "pacman.d/hooks" / HOOK).write_text(hook_text)
        (tmp / "pacman.d/hooks" / HOOK).chmod(0o644)
        seeded_pause = create_pause_via_guard()
        proc = run([str(remove_path)])
        require(proc.returncode == 0, f"remove with hook+pause failed: {proc.stdout}\n{proc.stderr}")
        require("Hibernation is not set up" not in proc.stdout, "remove treated hook/pause-only as not set up")
        require("Hibernation removed" in proc.stdout, f"remove did not report cleanup: {proc.stdout!r}")
        require(not path_present(tmp / "pacman.d/hooks" / HOOK), "remove left hook behind")
        require(not path_present(seeded_pause), "remove left pause policy behind")

        reset_machine(resume_configured=True, swapfile=True)
        clean_policy()
        (tmp / "pacman.d/hooks").mkdir(parents=True, exist_ok=True)
        (tmp / "pacman.d/hooks" / HOOK).write_text(hook_text)
        seeded_pause = create_pause_via_guard()
        proc = run([str(remove_path)], env=base_env(CMDLINE_RESUME="resume=UUID=test", UNSET_FAIL="1"))
        require(proc.returncode != 0, "remove should fail when resume cmdline teardown fails")
        require(path_present(tmp / "pacman.d/hooks" / HOOK), "remove deleted hook before resume teardown succeeded")
        require(path_present(seeded_pause), "remove deleted pause policy before resume teardown succeeded")

        reset_machine(resume_configured=True, swapfile=True)
        clean_policy()
        (tmp / "pacman.d/hooks").mkdir(parents=True, exist_ok=True)
        (tmp / "pacman.d/hooks" / HOOK).write_text(hook_text)
        seeded_pause = create_pause_via_guard()
        proc = run([str(remove_path)])
        require(proc.returncode == 0, f"successful remove failed: {proc.stdout}\n{proc.stderr}")
        require(not path_present(tmp / "pacman.d/hooks" / HOOK) and not path_present(seeded_pause), "remove left hook or pause behind")
        require(
            path_present(tmp / "rebuild.log") and read_output_regular(tmp / "rebuild.log", "rebuild log").strip() != "",
            "remove did not request initramfs rebuild",
        )

        # Migration: idempotent configured-only install, waiting case, and real install.
        reset_machine(resume_configured=False, swapfile=False)
        clean_policy()
        proc = run(["bash", str(migration_path)], env=base_env(OMARCHY_PATH=str(staged_app)))
        require(proc.returncode == 0, f"migration without resume config should no-op: {proc.stderr}")
        require(not path_present(tmp / "pacman.d/hooks" / HOOK), "migration installed hook without resume config")

        reset_machine(resume_configured=True, swapfile=False)
        clean_policy()
        proc = run(["bash", str(migration_path)], env=base_env(OMARCHY_PATH=str(tmp / "missing-pkg")))
        require(proc.returncode == 75, f"migration missing package assets should exit 75: rc={proc.returncode}")
        require(not path_present(tmp / "pacman.d/hooks" / HOOK), "migration installed hook without source asset")

        reset_machine(resume_configured=True, swapfile=False)
        clean_policy()
        pkg_root = tmp / "pkg-root"
        for rel in ("", "default", "default/libalpm", "default/libalpm/hooks"):
            mkdir_root_dir(pkg_root / rel)
        pkg_hook = pkg_root / "default/libalpm/hooks" / HOOK
        pkg_hook.write_text(hook_text)
        os.chmod(pkg_hook, 0o644)
        proc = run(["bash", str(migration_path)], env=base_env(OMARCHY_PATH=str(pkg_root), PACMAN_STATUS="1"))
        require(proc.returncode == 0, f"migration install failed: {proc.stdout}\n{proc.stderr}")
        require_regular_nofollow(tmp / "pacman.d/hooks" / HOOK, "migration hook")
        require(
            read_output_regular(tmp / "pacman.d/hooks" / HOOK, "migration hook") == hook_text,
            "migration installed wrong hook content",
        )
        check_policy_model()

        print("hibernate-kernel-upgrade-guard: all checks passed")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - verifier must turn any failure into reward 0
        print(f"FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1)
