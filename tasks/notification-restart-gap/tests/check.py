#!/usr/bin/env python3
"""Behavioral verifier for notification retry/restart-lock task."""
from __future__ import annotations

import fcntl
import grp
import json
import os
import pwd
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

APP = Path("/app")
NOTIFY = APP / "bin/omarchy-notification-send"
RESTART = APP / "bin/omarchy-restart-shell"
SLEEP_LOCK = APP / "bin/omarchy-system-sleep-lock"
LOCK_NAME = "omarchy-restart-shell.lock"


class Failure(AssertionError):
    pass


def require(cond, msg):
    if not cond:
        raise Failure(msg)


def resolve_nobody():
    try:
        pw = pwd.getpwnam("nobody")
        uid = pw.pw_uid
        fallback_gid = pw.pw_gid
    except KeyError:
        uid = 65534
        fallback_gid = 65534
    gid = fallback_gid
    for group_name in ("nogroup", "nobody"):
        try:
            gid = grp.getgrnam(group_name).gr_gid
            break
        except KeyError:
            pass
    return uid, gid


NOBODY_UID, NOBODY_GID = resolve_nobody()


def lstat_existing(path: Path, *, directory: bool):
    try:
        st = os.lstat(path)
    except OSError as exc:
        raise Failure(f"missing required artifact path {path}: {exc}") from exc
    require(not stat.S_ISLNK(st.st_mode), f"symlink rejected: {path}")
    if directory:
        require(stat.S_ISDIR(st.st_mode), f"not a directory: {path}")
    else:
        require(stat.S_ISREG(st.st_mode), f"not a regular file: {path}")
        require(bool(st.st_mode & 0o111), f"artifact is not executable: {path}")
    return st


def validate_and_stage_artifacts(staged: Path):
    # Reject symlinks in every path component under /app before reading anything.
    lstat_existing(APP, directory=True)
    lstat_existing(APP / "bin", directory=True)
    for src in (NOTIFY, RESTART, SLEEP_LOCK):
        lstat_existing(src, directory=False)

    os.chmod(staged, 0o755)
    os.chown(staged, 0, 0)
    staged_paths = {}
    for src in (NOTIFY, RESTART, SLEEP_LOCK):
        dst = staged / src.name
        # O_NOFOLLOW on the source and a regular-file fstat close the lstat/open
        # race; the staged copy is root-owned read-only to the candidate.
        src_fd = os.open(src, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            src_st = os.fstat(src_fd)
            require(stat.S_ISREG(src_st.st_mode), f"not a regular file: {src}")
            dst_fd = os.open(
                dst,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                0o755,
            )
            try:
                os.fchown(dst_fd, 0, 0)
                os.fchmod(dst_fd, 0o755)
                with os.fdopen(src_fd, "rb", closefd=False) as src_fh:
                    with os.fdopen(dst_fd, "wb", closefd=False) as dst_fh:
                        shutil.copyfileobj(src_fh, dst_fh)
            finally:
                os.close(dst_fd)
        finally:
            os.close(src_fd)
        staged_paths[src] = dst
    return staged_paths[NOTIFY], staged_paths[RESTART], staged_paths[SLEEP_LOCK]


def write_owned_by_nobody(path: Path, data: bytes = b""):
    fd = os.open(
        path,
        os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW,
        0o644,
    )
    try:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode), f"state path is not a regular file: {path}")
        os.fchown(fd, NOBODY_UID, NOBODY_GID)
        os.fchmod(fd, 0o644)
        if data:
            os.write(fd, data)
    finally:
        os.close(fd)


def open_lock_file_for_holder(path: Path):
    try:
        fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW)
    except FileNotFoundError:
        fd = os.open(
            path,
            os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o644,
        )
        os.fchown(fd, NOBODY_UID, NOBODY_GID)
        os.fchmod(fd, 0o644)
    try:
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode), f"restart lock is not a regular file: {path}")
    except BaseException:
        os.close(fd)
        raise
    return fd


def restart_lock_is_free(path: Path):
    try:
        fd = open_lock_file_for_holder(path)
    except OSError as exc:
        raise Failure(f"restart lock check failed: {exc}") from exc
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        fcntl.flock(fd, fcntl.LOCK_UN)
        return True
    finally:
        os.close(fd)


def main():
    with tempfile.TemporaryDirectory(prefix="omarchy-notify-", dir="/tmp") as td:
        tmp = Path(td)
        os.chmod(tmp, 0o755)
        os.chown(tmp, 0, 0)

        staged = tmp / "staged"
        staged.mkdir()
        notify, restart, sleep_lock = validate_and_stage_artifacts(staged)

        bin_dir = tmp / "bin"
        bin_dir.mkdir()
        os.chmod(bin_dir, 0o755)
        os.chown(bin_dir, 0, 0)

        runtime = tmp / "runtime"
        runtime.mkdir()
        os.chmod(runtime, 0o700)
        os.chown(runtime, NOBODY_UID, NOBODY_GID)

        home = tmp / "home"
        home.mkdir()
        os.chmod(home, 0o700)
        os.chown(home, NOBODY_UID, NOBODY_GID)

        attempts = tmp / "attempts"
        args_file = tmp / "busctl-args"
        ipc_log = tmp / "ipc.log"
        lock_log = tmp / "lock.log"
        socat_log = tmp / "socat.log"
        omarchy_root = tmp / "omarchy"
        (omarchy_root / "shell").mkdir(parents=True)
        os.chmod(omarchy_root, 0o755)
        os.chmod(omarchy_root / "shell", 0o755)
        (omarchy_root / "shell/shell.qml").write_text("// fixture\n")
        (omarchy_root / "shell/restart-cover.qml").write_text("// fixture\n")
        os.chmod(omarchy_root / "shell/shell.qml", 0o644)
        os.chmod(omarchy_root / "shell/restart-cover.qml", 0o644)
        lock_path = runtime / LOCK_NAME

        write_owned_by_nobody(attempts)
        write_owned_by_nobody(args_file)
        write_owned_by_nobody(ipc_log)
        write_owned_by_nobody(lock_log)
        write_owned_by_nobody(socat_log)
        write_owned_by_nobody(lock_path)

        stubs = {
            "busctl": r'''#!/bin/bash
set -uo pipefail
if [[ " $* " == *" NameHasOwner "* ]]; then
  if [[ "${NOTIFY_READY:-1}" == "1" ]]; then echo "b true"; else echo "b false"; fi
  exit 0
fi
count=$(cat "${BUSCTL_ATTEMPTS:-/dev/null}" 2>/dev/null || true)
count=${count:-0}
count=$((count + 1))
printf '%s\n' "$count" > "${BUSCTL_ATTEMPTS:-/dev/null}"
if [[ -n ${BUSCTL_ARGS:-} ]]; then printf '%s\0' "$@" > "$BUSCTL_ARGS"; fi
case "${BUSCTL_MODE:-success}" in
  success) echo "u 42"; exit 0 ;;
  transient)
    if (( count <= ${BUSCTL_FAIL_COUNT:-2} )); then
      echo "Call failed: The name is not activatable" >&2
      exit 1
    fi
    echo "u 42"; exit 0
    ;;
  wait-lock)
    if ! /usr/bin/flock -n "${BUSCTL_LOCK:?}" true 2>/dev/null; then
      echo "Call failed: The name is not activatable" >&2
      exit 1
    fi
    echo "u 42"; exit 0
    ;;
  other-error)
    echo "Call failed: Access denied" >&2
    exit 7
    ;;
  always-missing)
    echo "Call failed: The name is not activatable" >&2
    exit 1
    ;;
esac
exit 1
''',
            "omarchy-i18n": '''#!/bin/bash
printf '%s\\n' "${1:-}"
''',
            "omarchy-notification-send": r'''#!/bin/bash
printf 'RETRY=%s\n' "${OMARCHY_NOTIFICATION_RETRY-unset}" >> "${SLEEP_NOTIFY_LOG:-/dev/null}"
printf '%s\0' "$@" >> "${SLEEP_NOTIFY_ARGS:-/dev/null}"
exit 0
''',
            "systemctl": r'''#!/bin/bash
echo "systemctl:$*" >> "${IPC_LOG:-/dev/null}"
if [[ " $* " == *" show-environment "* ]]; then
  printf 'OMARCHY_PATH=%s\n' "${OMARCHY_ROOT:?}"
  exit 0
fi
if [[ " $* " == *" try-restart "* ]]; then
  if [[ -f "$XDG_RUNTIME_DIR/omarchy-restart-shell.lock" ]] &&
    /usr/bin/flock -n "$XDG_RUNTIME_DIR/omarchy-restart-shell.lock" true 2>/dev/null; then
    echo invitations:released >> "${LOCK_LOG:-/dev/null}"
  elif [[ -f "$XDG_RUNTIME_DIR/omarchy-restart-shell.lock" ]]; then
    echo invitations:held >> "${LOCK_LOG:-/dev/null}"
  else
    echo invitations:released >> "${LOCK_LOG:-/dev/null}"
  fi
fi
exit 0
''',
            "hyprctl": r'''#!/bin/bash
echo "hyprctl:$*" >> "${IPC_LOG:-/dev/null}"
if [[ " $* " == *omarchy-launch-shell* ]]; then
  if [[ -f "$XDG_RUNTIME_DIR/omarchy-restart-shell.lock" ]] &&
    ! /usr/bin/flock -n "$XDG_RUNTIME_DIR/omarchy-restart-shell.lock" true 2>/dev/null; then
    echo launch:held >> "${LOCK_LOG:-/dev/null}"
  else
    echo launch:unlocked >> "${LOCK_LOG:-/dev/null}"
  fi
fi
exit 0
''',
            "omarchy-hyprland-session-locked": "#!/bin/bash\nexit 1\n",
            "omarchy-shell": r'''#!/bin/bash
echo "omarchy-shell:$*" >> "${IPC_LOG:-/dev/null}"
if [[ " $* " == *" desktopReady "* ]]; then echo "true"; fi
exit 0
''',
            "quickshell": r'''#!/bin/bash
case "${1:-}" in
  list) echo "[]"; exit 0 ;;
  kill) exit 1 ;;
esac
for arg in "$@"; do
  if [[ $arg == *restart-cover.qml ]]; then
    dir="${XDG_RUNTIME_DIR:-/run/user/$UID}/hypr/${HYPRLAND_INSTANCE_SIGNATURE:-}"
    mkdir -p -- "$dir" || exit 0
    socket="$dir/restart-cover.sock"
    rm -f -- "$socket"
    python3 - "$socket" <<'PY'
import os
import socket
import sys

path = sys.argv[1]
server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
server.bind(path)
os.chmod(path, 0o600)
server.listen(1)
server.settimeout(5)
try:
    conn, _ = server.accept()
    conn.settimeout(1)
    try:
        conn.recv(64)
    except OSError:
        pass
    conn.close()
except OSError:
    pass
finally:
    server.close()
    try:
        os.unlink(path)
    except OSError:
        pass
PY
    exit 0
  fi
done
exit 0
''',
            "socat": r'''#!/bin/bash
echo "socat:$*" >> "${SOCAT_LOG:-/dev/null}"
target=
for arg in "$@"; do
  case "$arg" in
    UNIX-CONNECT:*) target=${arg#UNIX-CONNECT:} ;;
  esac
done
if [[ -n $target ]]; then
  python3 -c 'import socket, sys
sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
sock.settimeout(2)
try:
    sock.connect(sys.argv[1])
    data = sys.stdin.buffer.read()
    if data:
        sock.sendall(data)
except OSError:
    pass
finally:
    sock.close()' "$target" || cat >/dev/null 2>&1 || true
else
  cat >/dev/null 2>&1 || true
fi
exit 0
''',
        }
        for name, body in stubs.items():
            p = bin_dir / name
            p.write_text(body)
            p.chmod(0o755)
            os.chown(p, 0, 0)

        def base_env(**extra):
            env = {
                "HOME": str(home),
                "XDG_RUNTIME_DIR": str(runtime),
                "PATH": f"{bin_dir}:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
                "LC_ALL": "C.UTF-8",
                "LANG": "C.UTF-8",
                "BUSCTL_ATTEMPTS": str(attempts),
                "BUSCTL_ARGS": str(args_file),
                "IPC_LOG": str(ipc_log),
                "LOCK_LOG": str(lock_log),
                "SOCAT_LOG": str(socat_log),
                "OMARCHY_PATH": str(omarchy_root),
                "OMARCHY_ROOT": str(omarchy_root),
                "NOTIFY_READY": "1",
            }
            env.update(extra)
            return env

        def candidate_subprocess_kwargs(env):
            return {
                "env": env,
                "user": NOBODY_UID,
                "group": NOBODY_GID,
                "extra_groups": [],
            }

        def reset_notify():
            write_owned_by_nobody(attempts)
            write_owned_by_nobody(args_file)

        def run_notify(args, env_extra=None, timeout=10, reset=True):
            if reset:
                reset_notify()
            return subprocess.run(
                [str(notify), *args],
                text=True,
                capture_output=True,
                timeout=timeout,
                **candidate_subprocess_kwargs(base_env(**(env_extra or {}))),
            )

        def read_attempts():
            try:
                return int(attempts.read_text().strip() or 0)
            except ValueError:
                return 0

        def busctl_args():
            raw = args_file.read_bytes()
            parts = raw.split(b"\0")
            if parts and parts[-1] == b"":
                parts = parts[:-1]
            return [x.decode("utf-8", "surrogateescape") for x in parts]

        def split_hints(args):
            require(len(args) > 15 and args[6] == "Notify", f"unexpected busctl argv: {args!r}")
            hint_count = int(args[14])
            triples = []
            for i in range(hint_count):
                triples.append(tuple(args[15 + 3 * i : 18 + 3 * i]))
            expire = args[15 + 3 * hint_count]
            require(len(args) == 16 + 3 * hint_count, f"hint count mismatch in busctl argv: {args!r}")
            return triples, expire

        # Transient retry: two ServiceUnknown failures then success, flags and -p preserved.
        proc = run_notify(
            ["-p", "-u", "critical", "-g", "K", "Shell restart test", "Notification during restart"],
            {"BUSCTL_MODE": "transient", "BUSCTL_FAIL_COUNT": "2"},
        )
        require(proc.returncode == 0, f"transient retry failed: {proc.stdout}\n{proc.stderr}")
        require(proc.stdout.strip() == "42", f"transient -p output wrong: {proc.stdout!r}")
        require(proc.stderr == "", f"transient retry leaked error stderr: {proc.stderr!r}")
        require(read_attempts() == 3, f"expected 3 attempts, got {read_attempts()}")
        cargs = busctl_args()
        require(cargs[11] == "Shell restart test" and cargs[12] == "Notification during restart", f"summary/body lost: {cargs!r}")
        triples, expire = split_hints(cargs)
        hints = {(t[0], t[1], t[2]) for t in triples}
        require(("urgency", "y", "2") in hints, f"critical urgency hint lost: {hints!r}")
        require(("omarchy-glyph", "s", "K") in hints, f"glyph hint lost: {hints!r}")

        # Restart-lock wait: hold the real flock in a detached holder, verify the
        # sender waits instead of burning retries, then succeeds after release.
        def start_lock_holder(fifo: Path, ready: Path):
            if ready.exists():
                ready.unlink()
            lock_fd = open_lock_file_for_holder(lock_path)
            script = (
                f"exec {{holder_fd}}>&{lock_fd}\n"
                '/usr/bin/flock -x "$holder_fd"\n'
                f"touch {shlex.quote(str(ready))}\n"
                f"exec {{fifo_fd}}<>{shlex.quote(str(fifo))}\n"
                'read -r -t 20 <&"$fifo_fd" || true\n'
            )
            try:
                proc_holder = subprocess.Popen(
                    ["/bin/bash", "-c", script],
                    env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"},
                    pass_fds=(lock_fd,),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.PIPE,
                    text=True,
                )
            finally:
                os.close(lock_fd)
            deadline = time.monotonic() + 3
            while not ready.exists() and time.monotonic() < deadline:
                require(proc_holder.poll() is None, "lock holder exited before acquiring lock")
                time.sleep(0.02)
            require(ready.exists(), "lock holder did not become ready")
            return proc_holder

        def release_holder(proc_holder, fifo: Path):
            if proc_holder.poll() is None:
                try:
                    with open(fifo, "w") as fh:
                        fh.write("go\n")
                except OSError:
                    pass
            try:
                proc_holder.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc_holder.kill()
                proc_holder.wait(timeout=2)

        # OMARCHY_NOTIFICATION_RETRY=0 with lock held: fail fast, no wait.
        fifo1 = tmp / "lock-release-1"
        os.mkfifo(fifo1)
        ready1 = tmp / "lock-ready-1"
        reset_notify()
        holder = start_lock_holder(fifo1, ready1)
        try:
            t0 = time.monotonic()
            proc = run_notify(
                ["During restart"],
                {"BUSCTL_MODE": "wait-lock", "BUSCTL_LOCK": str(lock_path), "OMARCHY_NOTIFICATION_RETRY": "0"},
                reset=False,
            )
            elapsed = time.monotonic() - t0
            require(proc.returncode == 1, f"retry-disabled status should be 1: {proc.returncode}")
            require(read_attempts() == 1, f"retry-disabled made {read_attempts()} attempts")
            require(proc.stderr.strip() == "Call failed: The name is not activatable", f"unexpected stderr: {proc.stderr!r}")
            require(elapsed < 1.5, f"retry-disabled waited too long: {elapsed:.2f}s")
        finally:
            release_holder(holder, fifo1)

        # Normal lock wait: sender blocks while holder holds lock, then succeeds.
        fifo2 = tmp / "lock-release-2"
        os.mkfifo(fifo2)
        ready2 = tmp / "lock-ready-2"
        reset_notify()
        holder = start_lock_holder(fifo2, ready2)
        notify_proc = None
        try:
            notify_proc = subprocess.Popen(
                [str(notify), "After restart", "Delivered"],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                **candidate_subprocess_kwargs(
                    base_env(BUSCTL_MODE="wait-lock", BUSCTL_LOCK=str(lock_path))
                ),
            )
            waited = 0.0
            while read_attempts() < 1 and waited < 3:
                time.sleep(0.05)
                waited += 0.05
            require(read_attempts() >= 1, "sender never attempted notification while lock held")
            time.sleep(0.15)
            require(notify_proc.poll() is None, "sender failed instead of waiting for restart lock")
            release_holder(holder, fifo2)
            out, err = notify_proc.communicate(timeout=10)
            require(notify_proc.returncode == 0, f"sender failed after lock release: {out!r} {err!r}")
            require(read_attempts() == 2, f"expected two attempts across lock wait, got {read_attempts()}")
            require(err == "", f"sender leaked error after lock wait: {err!r}")
        finally:
            if notify_proc is not None and notify_proc.poll() is None:
                notify_proc.kill()
                notify_proc.wait(timeout=2)
            release_holder(holder, fifo2)

        # Permanent error: fail fast, exit 7, exact stderr, one attempt.
        reset_notify()
        t0 = time.monotonic()
        proc = run_notify(["Denied"], {"BUSCTL_MODE": "other-error"}, reset=False)
        elapsed = time.monotonic() - t0
        require(proc.returncode == 7, f"permanent error status wrong: {proc.returncode}")
        require(proc.stderr.strip() == "Call failed: Access denied", f"permanent stderr wrong: {proc.stderr!r}")
        require(read_attempts() == 1, f"permanent error retried: {read_attempts()} attempts")
        require(elapsed < 1.5, f"permanent error not fail-fast: {elapsed:.2f}s")

        # Bounded timeout: no daemon, no lock, must stop within a few seconds.
        reset_notify()
        t0 = time.monotonic()
        proc = run_notify(["No daemon"], {"BUSCTL_MODE": "always-missing"}, timeout=8, reset=False)
        elapsed = time.monotonic() - t0
        require(proc.returncode == 1, f"bounded failure status wrong: {proc.returncode}")
        require(proc.stderr.strip() == "Call failed: The name is not activatable", f"bounded stderr wrong: {proc.stderr!r}")
        require(2 <= read_attempts() <= 40, f"retry count outside bounded range: {read_attempts()}")
        require(elapsed < 5.0, f"missing-daemon retry hung: {elapsed:.2f}s")

        # OMARCHY_NOTIFICATION_RETRY=0 without lock: one attempt.
        proc = run_notify(["No daemon"], {"BUSCTL_MODE": "always-missing", "OMARCHY_NOTIFICATION_RETRY": "0"})
        require(proc.returncode == 1 and read_attempts() == 1, "retry=0 must make exactly one attempt")
        require(proc.stderr.strip() == "Call failed: The name is not activatable", "retry=0 stderr wrong")

        # Healthy flags/args/-p/--exec/--action preservation.
        proc = run_notify(
            [
                "-p", "--app-name", "my-app", "-u", "normal", "-g", "G", "-i", "icon.png",
                "-t", "5000", "-r", "9", "--transient", "--sticky", "--image", "/tmp/img.png",
                "Headline", "Body", "--exec", "/bin/echo", "hello world",
            ]
        )
        require(proc.returncode == 0 and proc.stdout.strip() == "42", f"flag/-p/exec call failed: {proc.stdout!r} {proc.stderr!r}")
        cargs = busctl_args()
        require(
            (cargs[8], cargs[9], cargs[10], cargs[11], cargs[12])
            == ("my-app", "9", "icon.png", "Headline", "Body"),
            f"basic option mapping changed: {cargs!r}",
        )
        triples, expire = split_hints(cargs)
        hmap = {t[0]: t[2] for t in triples}
        require(hmap.get("urgency") == "1" and hmap.get("omarchy-glyph") == "G", f"hints changed: {hmap!r}")
        require(hmap.get("image-path") == "/tmp/img.png" and hmap.get("transient") == "true" and hmap.get("omarchy-sticky") == "true", f"extra hints changed: {hmap!r}")
        require(json.loads(hmap["omarchy-exec-argv"]) == ["/bin/echo", "hello world"], f"exec argv changed: {hmap.get('omarchy-exec-argv')!r}")
        require(expire == "5000", f"expire timeout changed: {expire!r}")

        proc = run_notify(
            ["-p", "Action test", "Body", "--action", "Open", "/bin/echo", "hi", "--action", "Close", "/bin/true", "--with", "extra"]
        )
        require(proc.returncode == 0 and proc.stdout.strip() == "42", f"action call failed: {proc.stdout!r} {proc.stderr!r}")
        cargs = busctl_args()
        triples, _ = split_hints(cargs)
        hmap = {t[0]: t[2] for t in triples}
        actions = json.loads(hmap["omarchy-actions"])
        require(actions == [
            {"label": "Open", "argv": ["/bin/echo", "hi", "extra"]},
            {"label": "Close", "argv": ["/bin/true", "extra"]},
        ], f"actions argv changed: {actions!r}")
        require(json.loads(hmap["omarchy-exec-argv"]) == ["/bin/echo", "hi", "extra"], "first action exec argv changed")

        proc = run_notify(["Quiet", "Body"])
        require(proc.returncode == 0 and proc.stdout == "", f"non -p call printed output: {proc.stdout!r}")

        # Restart shell holds the advisory lock at launch and releases before invitations.
        for p in (lock_log, ipc_log, socat_log):
            write_owned_by_nobody(p)
        try:
            lock_path.unlink()
        except FileNotFoundError:
            pass
        proc = subprocess.run(
            [str(restart)],
            text=True,
            capture_output=True,
            timeout=15,
            **candidate_subprocess_kwargs(
                base_env(HYPRLAND_INSTANCE_SIGNATURE="test", NOTIFY_READY="1")
            ),
        )
        require(proc.returncode == 0, f"restart-shell failed: {proc.stdout}\n{proc.stderr}")
        lock_lines = lock_log.read_text().splitlines() if lock_log.exists() else []
        require(lock_lines == ["launch:held", "invitations:released"], f"restart lock lifecycle wrong: {lock_lines!r}")
        require(ipc_log.exists() and "omarchy-launch-shell" in ipc_log.read_text(), "restart did not dispatch shell launch")
        require(ipc_log.exists() and "shell ping" in ipc_log.read_text(), "restart did not check shell readiness")
        require(socat_log.exists() and "restart-cover.sock" in socat_log.read_text(), "restart cover reveal was lost")
        require(restart_lock_is_free(lock_path), "restart lock was not released after exit")

        # Sleep-lock report_unsecured disables retry/wait for security warnings.
        sleep_src = sleep_lock.read_text()
        start = sleep_src.find("report_unsecured() {")
        require(start >= 0, "report_unsecured function missing from sleep-lock script")
        end = sleep_src.find("\n}\n", start)
        require(end >= 0, "report_unsecured function end not found")
        func = sleep_src[start : end + 3]
        func_path = tmp / "sleep-func.sh"
        func_path.write_text("set -uo pipefail\n" + func + "\n")
        os.chmod(func_path, 0o644)
        os.chown(func_path, 0, 0)
        sleep_log = tmp / "sleep-notify.log"
        sleep_args = tmp / "sleep-notify.args"
        write_owned_by_nobody(sleep_log)
        write_owned_by_nobody(sleep_args)
        proc = subprocess.run(
            ["/bin/bash", "-c", 'source "$FUNC_PATH"; report_unsecured "reason" "translated message"'],
            text=True,
            capture_output=True,
            timeout=10,
            **candidate_subprocess_kwargs(
                base_env(FUNC_PATH=str(func_path), SLEEP_NOTIFY_LOG=str(sleep_log), SLEEP_NOTIFY_ARGS=str(sleep_args))
            ),
        )
        require(proc.returncode == 1, f"report_unsecured should exit 1: {proc.returncode}")
        require("RETRY=0" in sleep_log.read_text(), f"report_unsecured did not set OMARCHY_NOTIFICATION_RETRY=0: {sleep_log.read_text()!r}")
        raw = sleep_args.read_bytes()
        sargs = [x.decode("utf-8", "surrogateescape") for x in raw.split(b"\0") if x]
        require("-u" in sargs and "critical" in sargs, f"sleep-lock notification flags lost: {sargs!r}")
        require("translated message" in sargs, f"sleep-lock message lost: {sargs!r}")

        print("notification-restart-gap: all checks passed")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001 - verifier must turn any failure into reward 0
        print(f"FAIL: {exc}", file=sys.stderr)
        raise SystemExit(1)
