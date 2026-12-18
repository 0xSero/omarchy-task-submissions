"""Separate, offline verifier for omarchy-restart-shell (PR #12983).

Runs isolated test cases in parallel (each with its own XDG_RUNTIME_DIR and
HOME) so the two 30s frozen-shell cases complete concurrently in ~35s total.
"""

import concurrent.futures
import json
import os
import shutil
import signal
import subprocess
import time
from pathlib import Path

RESTART_SHELL = "/app/omarchy/bin/omarchy-restart-shell"
LAUNCH_SHELL = "/app/omarchy/bin/omarchy-launch-shell"
QUICKSHELL = "/usr/local/bin/quickshell"
OMARCHY_PATH = "/app/omarchy"
WORK = Path("/logs/verifier/cases")


def proc_running(pid: int) -> bool:
    try:
        text = Path(f"/proc/{pid}/stat").read_text()
        state = text.rsplit(") ", 1)[1].split(" ", 1)[0]
        return state in ("R", "S", "D", "T")
    except (OSError, IndexError):
        return False


def find_launchers_for_runtime(runtime_dir: str) -> list[int]:
    """Find live omarchy-launch-shell processes belonging to this case's XDG_RUNTIME_DIR."""
    pids = []
    needle_env = f"XDG_RUNTIME_DIR={runtime_dir}".encode()
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if not proc_running(pid):
            continue
        try:
            cmdline = (entry / "cmdline").read_bytes()
            environ = (entry / "environ").read_bytes()
        except OSError:
            continue
        if b"/omarchy-launch-shell\x00" in cmdline and needle_env in environ.split(b"\x00"):
            pids.append(pid)
    return pids


class Case:
    def __init__(self, name: str):
        self.name = name
        self.dir = WORK / name
        if self.dir.exists():
            shutil.rmtree(self.dir)
        self.home = self.dir / "home"
        self.runtime = self.dir / "run"
        (self.home / ".local/state/omarchy/current").mkdir(parents=True)
        (self.runtime / "qs-instances").mkdir(parents=True)
        self.event_log = self.dir / "events.log"
        self.dispatch_log = self.dir / "dispatch.log"
        self.logger_log = self.dir / "logger.log"
        for p in (self.event_log, self.dispatch_log, self.logger_log):
            p.write_text("")
        self.extra_procs: list[subprocess.Popen] = []

    def env(self, extra: dict | None = None) -> dict:
        e = {
            "HOME": str(self.home),
            "OMARCHY_PATH": OMARCHY_PATH,
            "XDG_RUNTIME_DIR": str(self.runtime),
            "PATH": "/app/omarchy/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/bin",
            "TEST_EVENT_LOG": str(self.event_log),
            "TEST_DISPATCH_LOG": str(self.dispatch_log),
            "TEST_LOGGER_LOG": str(self.logger_log),
            "LANG": "C.UTF-8",
        }
        if extra:
            e.update(extra)
        return e

    def live_instances(self) -> list[dict]:
        out = []
        for p in sorted((self.runtime / "qs-instances").glob("*.json")):
            try:
                data = json.loads(p.read_text())
            except (OSError, json.JSONDecodeError):
                continue
            pid = int(data.get("pid", 0))
            if pid > 1 and proc_running(pid):
                out.append(data)
        return out

    def wait_for_instance(self, config_path: str, exclude_pids: set[int] | None = None, timeout: float = 5.0) -> dict:
        exclude = exclude_pids or set()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for inst in self.live_instances():
                if inst["config_path"] == config_path and inst["pid"] not in exclude:
                    return inst
            time.sleep(0.05)
        raise AssertionError(f"{self.name}: timed out waiting for quickshell {config_path}")

    def start_supervised_shell(self, extra_env: dict | None = None) -> tuple[subprocess.Popen, int]:
        launcher = subprocess.Popen(
            [LAUNCH_SHELL],
            env=self.env(extra_env),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        self.extra_procs.append(launcher)
        inst = self.wait_for_instance(f"{OMARCHY_PATH}/shell/shell.qml")
        return launcher, inst["pid"]

    def start_raw_quickshell(self, config_dir: str, extra_args: list[str] | None = None, extra_env: dict | None = None) -> tuple[subprocess.Popen, int]:
        cmd = [QUICKSHELL, "-p", config_dir] + (extra_args or [])
        proc = subprocess.Popen(
            cmd,
            env=self.env(extra_env),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        self.extra_procs.append(proc)
        inst = self.wait_for_instance(f"{config_dir.rstrip('/')}/shell.qml")
        return proc, inst["pid"]

    def run_restart(self, extra_env: dict | None = None, timeout: float = 120.0) -> subprocess.CompletedProcess:
        return subprocess.run(
            [RESTART_SHELL],
            env=self.env(extra_env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
        )

    def close(self) -> None:
        # Clean up any launchers or quickshell instances tied to this case's runtime dir
        for pid in find_launchers_for_runtime(str(self.runtime)):
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        for inst in self.live_instances():
            try:
                os.kill(inst["pid"], signal.SIGKILL)
            except ProcessLookupError:
                pass
        for p in self.extra_procs:
            if p.poll() is None:
                try:
                    os.kill(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            try:
                p.wait(timeout=2)
            except subprocess.TimeoutExpired:
                pass


def case_frozen_session_shell_with_supervisor() -> str:
    case = Case("frozen-session-shell")
    try:
        old_launcher, old_shell_pid = case.start_supervised_shell()

        # Start an unrelated user Quickshell config that must NOT be killed
        bystander_dir = case.dir / "user-bar"
        bystander_dir.mkdir()
        (bystander_dir / "shell.qml").write_text("// user bar\n")
        _, bystander_pid = case.start_raw_quickshell(str(bystander_dir))

        # Freeze the Omarchy shell with SIGSTOP so IPC and SIGTERM both fail
        os.kill(old_shell_pid, signal.SIGSTOP)
        time.sleep(0.1)

        res = case.run_restart(timeout=120.0)
        assert res.returncode == 0, f"{case.name}: restart exited {res.returncode}: {res.stderr}"
        assert not proc_running(old_shell_pid), f"{case.name}: frozen shell {old_shell_pid} is still running"

        # Wait past omarchy-launch-shell's 1s crash-relaunch backoff to detect any duplicate relaunch
        time.sleep(1.6)

        assert not proc_running(old_launcher.pid), (
            f"{case.name}: old launcher {old_launcher.pid} did not stand down"
        )
        logger_out = case.logger_log.read_text()
        assert "relaunching" not in logger_out, (
            f"{case.name}: old launcher treated kill as a crash and relaunched: {logger_out!r}"
        )

        # Exactly one fresh Omarchy shell and one fresh launcher
        omarchy_insts = [
            i for i in case.live_instances() if i["config_path"] == f"{OMARCHY_PATH}/shell/shell.qml"
        ]
        assert len(omarchy_insts) == 1, f"{case.name}: expected 1 Omarchy shell, found {omarchy_insts}"
        assert omarchy_insts[0]["pid"] != old_shell_pid

        launchers = find_launchers_for_runtime(str(case.runtime))
        assert len(launchers) == 1, f"{case.name}: expected 1 omarchy-launch-shell, found {launchers}"
        assert launchers[0] != old_launcher.pid

        # Bystander non-Omarchy Quickshell must still be alive
        assert proc_running(bystander_pid), f"{case.name}: unrelated Quickshell {bystander_pid} was killed"
        return f"PASS {case.name}"
    finally:
        case.close()


def case_healthy_slow_shell_polite_exit() -> str:
    case = Case("healthy-slow-polite")
    try:
        old_launcher, old_shell_pid = case.start_supervised_shell(extra_env={"QS_POLITE_DELAY": "0.8"})

        res = case.run_restart(timeout=30.0)
        assert res.returncode == 0, f"{case.name}: restart exited {res.returncode}: {res.stderr}"
        assert not proc_running(old_shell_pid), f"{case.name}: old shell still running"

        events = case.event_log.read_text().splitlines()
        assert f"polite-exit {old_shell_pid}" in events, (
            f"{case.name}: healthy slow shell was killed instead of exiting politely via IPC: {events}"
        )
        assert "relaunching" not in case.logger_log.read_text(), f"{case.name}: unexpected crash relaunch"

        time.sleep(0.3)
        omarchy_insts = [
            i for i in case.live_instances() if i["config_path"] == f"{OMARCHY_PATH}/shell/shell.qml"
        ]
        assert len(omarchy_insts) == 1 and omarchy_insts[0]["pid"] != old_shell_pid
        return f"PASS {case.name}"
    finally:
        case.close()


def case_frozen_deleted_worktree_shell() -> str:
    case = Case("frozen-deleted-worktree")
    try:
        old_launcher, old_shell_pid = case.start_supervised_shell()

        # Launch a wedged stray Omarchy shell from a worktree, then delete the worktree dir
        wt_root = case.dir / "deleted-worktree"
        (wt_root / "shell").mkdir(parents=True)
        (wt_root / "shell/shell.qml").write_text("// worktree shell\n")
        _, wt_pid = case.start_raw_quickshell(
            str(wt_root / "shell"),
            extra_args=["--wedged"],
            extra_env={"OMARCHY_PATH": str(wt_root)},
        )
        shutil.rmtree(wt_root)

        res = case.run_restart(timeout=120.0)
        assert res.returncode == 0, f"{case.name}: restart exited {res.returncode}: {res.stderr}"
        assert not proc_running(wt_pid), f"{case.name}: frozen deleted-worktree shell {wt_pid} survived"
        assert not proc_running(old_shell_pid), f"{case.name}: old session shell survived"

        omarchy_insts = [
            i for i in case.live_instances() if i["config_path"].endswith("/shell/shell.qml")
        ]
        assert len(omarchy_insts) == 1, f"{case.name}: expected 1 Omarchy shell, got {omarchy_insts}"
        assert omarchy_insts[0]["config_path"] == f"{OMARCHY_PATH}/shell/shell.qml"
        return f"PASS {case.name}"
    finally:
        case.close()


def case_locked_session_refuses_restart() -> str:
    case = Case("locked-session-refuses")
    try:
        launcher, shell_pid = case.start_supervised_shell()
        res = case.run_restart(
            extra_env={
                "TEST_LOCKED": "1",
                "TEST_LOCK_STATUS": '{"secure": true, "requested": false}',
            },
            timeout=15.0,
        )
        assert res.returncode != 0, f"{case.name}: restart succeeded while session was locked"
        assert proc_running(shell_pid), f"{case.name}: locked shell was killed"
        assert proc_running(launcher.pid), f"{case.name}: launcher was killed while locked"
        assert case.dispatch_log.read_text().strip() == "", f"{case.name}: dispatched new shell while locked"
        return f"PASS {case.name}"
    finally:
        case.close()


def main() -> None:
    assert Path(RESTART_SHELL).is_file(), f"{RESTART_SHELL} is missing"
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)

    tests = [
        case_frozen_session_shell_with_supervisor,
        case_healthy_slow_shell_polite_exit,
        case_frozen_deleted_worktree_shell,
        case_locked_session_refuses_restart,
    ]
    failures = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(tests)) as pool:
        futs = {pool.submit(fn): fn.__name__ for fn in tests}
        for fut in concurrent.futures.as_completed(futs):
            name = futs[fut]
            try:
                print(fut.result(), flush=True)
            except Exception as exc:
                failures.append((name, exc))
                print(f"FAIL {name}: {exc}", flush=True)

    if failures:
        raise AssertionError("; ".join(f"{n}: {e}" for n, e in failures))
    print("all checks passed", flush=True)


if __name__ == "__main__":
    main()
