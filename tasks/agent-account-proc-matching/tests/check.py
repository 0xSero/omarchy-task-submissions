"""Verifier for agent-account-proc-matching using real /proc/<pid> processes."""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import pwd
import random
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TARGET = Path("/app/omarchy-agent-account-state")
PROVIDERS = ("claude", "codex", "grok", "agy")
ENV_VARS = {
    "claude": "CLAUDE_CONFIG_DIR",
    "codex": "CODEX_HOME",
    "grok": "GROK_HOME",
    "agy": "HOME",
}

_PTRACE_TRACEME = 0
_LIBC = ctypes.CDLL(None, use_errno=True)

_CHILD_CODE = """
import importlib.machinery
import importlib.util
import json
import os
import sys
from pathlib import Path

target = sys.argv[1]
fd = int(sys.argv[2])
nonce = sys.argv[3]
fn_name = sys.argv[4]
raw_args = json.loads(sys.argv[5])
drop_nobody = sys.argv[6] == "1"

loader = importlib.machinery.SourceFileLoader("omarchy_account_state_under_test", target)
spec = importlib.util.spec_from_loader(loader.name, loader)
if spec is None:
    raise RuntimeError("Could not create module spec")
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
loader.exec_module(mod)

if drop_nobody:
    import pwd
    nobody = pwd.getpwnam("nobody")
    os.setgid(nobody.pw_gid)
    os.setuid(nobody.pw_uid)

args = [Path(a["path"]) if isinstance(a, dict) and a.get("__path__") else a for a in raw_args]
res = getattr(mod, fn_name)(*args)
payload = json.dumps({"nonce": nonce, "caller_pid": os.getpid(), "result": res}).encode("utf-8")
with os.fdopen(fd, "wb") as out:
    out.write(payload)
"""


def call_candidate(
    fn_name: str,
    args: list[object],
    *,
    cwd: Path,
    env: dict[str, str],
    drop_nobody: bool = False,
) -> tuple[int, list[int]]:
    """Invoke a candidate function in an isolated child subprocess with nonce verification."""
    if not TARGET.is_file():
        raise AssertionError(f"Missing target file: {TARGET}")
    encoded_args = [
        {"__path__": True, "path": str(a)} if isinstance(a, Path) else a
        for a in args
    ]
    nonce = secrets.token_hex(16)
    r_fd, w_fd = os.pipe()
    try:
        proc = subprocess.run(
            [
                sys.executable,
                "-I",
                "-c",
                _CHILD_CODE,
                str(TARGET),
                str(w_fd),
                nonce,
                fn_name,
                json.dumps(encoded_args),
                "1" if drop_nobody else "0",
            ],
            cwd=str(cwd),
            env=env,
            pass_fds=(w_fd,),
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        os.close(w_fd)
        w_fd = -1
        with os.fdopen(r_fd, "rb") as reader:
            r_fd = -1
            raw = reader.read()
    finally:
        if w_fd >= 0:
            os.close(w_fd)
        if r_fd >= 0:
            os.close(r_fd)

    if proc.returncode != 0:
        raise AssertionError(
            f"Candidate call {fn_name}({args!r}) failed (rc={proc.returncode}): {proc.stderr.strip()}"
        )
    if not raw:
        raise AssertionError(
            f"Candidate call {fn_name}({args!r}) exited 0 without returning a result (possible early exit cheat)"
        )
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AssertionError(f"Candidate call {fn_name}({args!r}) returned invalid JSON: {exc}") from exc
    if data.get("nonce") != nonce:
        raise AssertionError(f"Candidate call {fn_name}({args!r}) nonce mismatch")
    caller_pid = data.get("caller_pid")
    if type(caller_pid) is not int:
        raise AssertionError(f"Candidate call {fn_name}({args!r}) missing caller_pid")
    result = data.get("result")
    if not isinstance(result, list) or not all(type(x) is int for x in result):
        raise AssertionError(f"Candidate call {fn_name}({args!r}): expected list[int], got {result!r}")
    if len(result) != len(set(result)):
        raise AssertionError(f"Candidate call {fn_name}({args!r}): duplicate PIDs in {result!r}")
    if caller_pid in result:
        raise AssertionError(f"Candidate call {fn_name}({args!r}): must exclude caller PID {caller_pid}")
    return caller_pid, result


def wait_frozen(pid: int, *, stopping: bool, timeout: float = 3.0) -> int:
    deadline = time.monotonic() + timeout
    while True:
        child, status = os.waitpid(pid, os.WNOHANG | os.WUNTRACED)
        # A late exec trap may still be pending after SIGKILL.
        if child and (stopping or not os.WIFSTOPPED(status)):
            return status
        if time.monotonic() >= deadline:
            event = "exec trap" if stopping else "exit after SIGKILL"
            raise TimeoutError(f"Process fixture timed out waiting for {event} (pid={pid})")
        time.sleep(0.005)


class ProcPool:
    """Spawn live and execve-stopped real processes and unconditionally reap all of them."""

    def __init__(self) -> None:
        self._procs: list[subprocess.Popen[bytes]] = []
        self._frozen: list[int] = []

    def __enter__(self) -> ProcPool:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        cleanup_error = None
        for pid in reversed(self._frozen.copy()):
            try:
                self.kill(pid)
            except TimeoutError as error:
                cleanup_error = error
        for proc in reversed(self._procs):
            if proc.stdin is not None:
                try:
                    proc.stdin.close()
                except OSError:
                    pass
            if proc.poll() is None:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        self._procs.clear()
        if cleanup_error and exc_type is None:
            raise cleanup_error

    def spawn_live(
        self,
        argv: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
        keep_stdin_pipe: bool = False,
        wait_head: str | None = None,
    ) -> int:
        proc = subprocess.Popen(
            argv,
            cwd=str(cwd),
            env=env,
            stdin=subprocess.PIPE if keep_stdin_pipe else subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        self._procs.append(proc)
        deadline = time.monotonic() + 2.0
        head = os.fsencode(wait_head or argv[0])
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"Child exited early ({proc.returncode}): {argv!r}")
            try:
                raw = Path(f"/proc/{proc.pid}/cmdline").read_bytes()
                if raw.startswith(head + b"\0") or raw == head or raw == head + b"\0":
                    return proc.pid
            except OSError:
                pass
            time.sleep(0.01)
        raise RuntimeError(f"Timed out waiting for child in /proc: {argv!r}")

    def spawn_frozen(
        self,
        exe_path: Path,
        argv: list[str],
        *,
        cwd: Path,
        env: dict[str, str],
    ) -> int:
        """Execve exe_path with exact argv/env/cwd and stop atomically via PTRACE_TRACEME."""
        devnull = os.open(os.devnull, os.O_RDWR)
        try:
            pid = os.fork()
            if pid == 0:
                try:
                    os.setsid()
                    os.chdir(str(cwd))
                    os.dup2(devnull, 0)
                    os.dup2(devnull, 1)
                    os.dup2(devnull, 2)
                    if devnull > 2:
                        os.close(devnull)
                    if _LIBC.ptrace(_PTRACE_TRACEME, 0, 0, 0) != 0:
                        os._exit(97)
                    os.execve(str(exe_path), argv, env)
                except BaseException:
                    os._exit(98)
                os._exit(99)
        finally:
            os.close(devnull)

        self._frozen.append(pid)
        status = wait_frozen(pid, stopping=True)
        if os.WIFEXITED(status) or os.WIFSIGNALED(status):
            self._frozen.remove(pid)  # Already reaped. Never signal a recycled PID.
            code = os.waitstatus_to_exitcode(status)
            if code == 97:
                raise PermissionError(
                    "Process fixture permission failure: PTRACE_TRACEME denied "
                    "(child exit 97). Check sandbox ptrace permissions."
                )
            raise RuntimeError(f"Frozen child exited before exec trap (exit={code}): {argv!r}")
        if not os.WIFSTOPPED(status) or os.WSTOPSIG(status) != signal.SIGTRAP:
            raise RuntimeError(f"Frozen child failed to stop at execve (status={status}): {argv!r}")
        raw = Path(f"/proc/{pid}/cmdline").read_bytes()
        expected_raw = b"\0".join(os.fsencode(a) for a in argv) + b"\0"
        if raw != expected_raw:
            raise RuntimeError(f"Frozen child cmdline mismatch: got {raw!r}, expected {expected_raw!r}")
        return pid

    def kill(self, pid: int) -> None:
        if pid in self._frozen:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                wait_frozen(pid, stopping=False)
            except ChildProcessError:
                pass
            self._frozen.remove(pid)
            return
        for proc in self._procs:
            if proc.pid == pid:
                if proc.stdin is not None:
                    try:
                        proc.stdin.close()
                    except OSError:
                        pass
                if proc.poll() is None:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    proc.wait(timeout=5)
                return


def base_env(**overrides: str | None) -> dict[str, str]:
    env = {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin")}
    for key, val in overrides.items():
        if val is None:
            env.pop(key, None)
        else:
            env[key] = val
    return env


def make_nested_dir(root: Path, rng: random.Random, label: str) -> Path:
    depth = rng.randint(1, 3)
    path = root.joinpath(*[f"{label} d{idx}" for idx in range(depth)])
    path.mkdir(parents=True, exist_ok=True)
    return path


def make_symlink_chain(root: Path, target: Path, rng: random.Random, name: str) -> Path:
    hops = rng.randint(1, 2)
    cur = target
    for hop in range(hops):
        link = root / f"{name} link {hop}"
        link.symlink_to(cur)
        cur = link
    return cur


def make_named_bin(path: Path) -> Path:
    """Copy /usr/bin/sleep to path so both argv[0] and /proc/<pid>/exe have the target basename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2("/usr/bin/sleep", path)
    path.chmod(0o755)
    return path


def make_py_blocker(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("import sys\nsys.stdin.readline()\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def make_sh_blocker(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("read -r _\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def make_fifo(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    os.mkfifo(path)
    return path


def assert_exact_pids(
    label: str,
    got_list: list[int],
    *,
    expected: set[int],
    forbidden: set[int],
) -> None:
    got = set(got_list)
    missing = expected - got
    extra_forbidden = forbidden & got
    unexpected = got - expected - forbidden
    if missing or extra_forbidden or unexpected:
        parts = []
        if missing:
            parts.append(f"missed={sorted(missing)}")
        if extra_forbidden:
            parts.append(f"falsely_matched={sorted(extra_forbidden)}")
        if unexpected:
            parts.append(f"unexpected_or_fabricated={sorted(unexpected)}")
        raise AssertionError(f"{label}: {', '.join(parts)} (got={sorted(got)})")


def test_home_users(root: Path, rng: random.Random) -> None:
    for provider in PROVIDERS:
        env_var = ENV_VARS[provider]
        other_vars = [v for k, v in ENV_VARS.items() if k != provider]
        case = root / f"hu {provider}"
        target_home = make_nested_dir(case, rng, "acct home")
        child_inside = target_home / "sub dir" / "inner"
        child_inside.mkdir(parents=True)
        other_cwd = case / "caller elsewhere"
        other_cwd.mkdir()
        other_parent = case / "other parent"
        other_home = other_parent / "other acct"
        other_home.mkdir(parents=True)
        link_chain = make_symlink_chain(case, target_home, rng, "home")
        rel_link = case / "rel link"
        rel_link.symlink_to(target_home)

        # symlink/.. crossing directory boundaries:
        #   other_cwd/link_to_child/..  -> target_home (NOT other_cwd!)
        #   target_home/link_to_other/.. -> other_parent (NOT target_home!)
        link_to_child = other_cwd / "link_to_child"
        link_to_child.symlink_to(target_home / "sub dir")
        link_to_other = target_home / "link_to_other"
        link_to_other.symlink_to(other_home)

        with ProcPool() as pool:
            expected: set[int] = set()
            forbidden: set[int] = set()

            expected.add(pool.spawn_live(["/bin/sleep", "60"], cwd=target_home, env=base_env(**{env_var: "."})))
            expected.add(pool.spawn_live(["/bin/sleep", "60"], cwd=child_inside, env=base_env(**{env_var: "../.."})))
            expected.add(
                pool.spawn_live(["/bin/sleep", "60"], cwd=case, env=base_env(**{env_var: f"./{rel_link.name}/"}))
            )
            expected.add(
                pool.spawn_live(["/bin/sleep", "60"], cwd=other_cwd, env=base_env(**{env_var: f"{target_home}/"}))
            )
            expected.add(
                pool.spawn_live(["/bin/sleep", "60"], cwd=other_cwd, env=base_env(**{env_var: str(link_chain)}))
            )
            # symlink/.. resolves to target_home across directory boundary.
            expected.add(
                pool.spawn_live(["/bin/sleep", "60"], cwd=other_cwd, env=base_env(**{env_var: f"{link_to_child}/.."}))
            )
            # Relative symlink/.. from other_cwd.
            expected.add(
                pool.spawn_live(
                    ["/bin/sleep", "60"],
                    cwd=other_cwd,
                    env=base_env(**{env_var: f"{link_to_child.name}/.."}),
                )
            )

            # Negative: symlink/.. leaving target_home into other_parent.
            forbidden.add(
                pool.spawn_live(["/bin/sleep", "60"], cwd=other_cwd, env=base_env(**{env_var: f"{link_to_other}/.."}))
            )
            # Negative: relative "." from a different cwd.
            forbidden.add(pool.spawn_live(["/bin/sleep", "60"], cwd=other_cwd, env=base_env(**{env_var: "."})))
            # Negative: different absolute directory.
            forbidden.add(
                pool.spawn_live(["/bin/sleep", "60"], cwd=target_home, env=base_env(**{env_var: str(other_home)}))
            )
            # Negative: empty env var from other cwd and from target_home.
            forbidden.add(pool.spawn_live(["/bin/sleep", "60"], cwd=other_cwd, env=base_env(**{env_var: ""})))
            forbidden.add(pool.spawn_live(["/bin/sleep", "60"], cwd=target_home, env=base_env(**{env_var: ""})))
            # Negative: unset env var from inside target_home.
            forbidden.add(pool.spawn_live(["/bin/sleep", "60"], cwd=target_home, env=base_env()))
            # Negative: wrong provider env var keys pointing directly to target_home.
            for wrong_var in other_vars:
                forbidden.add(
                    pool.spawn_live(["/bin/sleep", "60"], cwd=other_cwd, env=base_env(**{wrong_var: str(target_home)}))
                )

            # Caller env itself matches target_home so forgetting pid == os.getpid() fails!
            _, got1 = call_candidate(
                "home_users",
                [provider, target_home],
                cwd=other_cwd,
                env=base_env(**{env_var: str(target_home)}),
            )
            assert_exact_pids(
                f"home_users({provider}, caller=other_cwd)",
                got1,
                expected=expected,
                forbidden=forbidden,
            )

            _, got2 = call_candidate(
                "home_users",
                [provider, target_home],
                cwd=target_home,
                env=base_env(**{env_var: "."}),
            )
            assert_exact_pids(
                f"home_users({provider}, caller=target_home)",
                got2,
                expected=expected,
                forbidden=forbidden,
            )

            _, got3 = call_candidate(
                "home_users",
                [provider, Path(f"{link_chain}/")],
                cwd=other_cwd,
                env=base_env(**{env_var: str(link_chain)}),
            )
            assert_exact_pids(
                f"home_users({provider}, home=symlink/)",
                got3,
                expected=expected,
                forbidden=forbidden,
            )

            # Unreadable /proc/<pid>/environ check: run as nobody against root-owned pool processes.
            if os.geteuid() == 0:
                try:
                    pwd.getpwnam("nobody")
                    _, got_unreadable = call_candidate(
                        "home_users",
                        [provider, target_home],
                        cwd=Path("/"),
                        env=base_env(**{env_var: str(target_home)}),
                        drop_nobody=True,
                    )
                    assert_exact_pids(
                        f"home_users({provider}, unreadable /proc as nobody)",
                        got_unreadable,
                        expected=set(),
                        forbidden=expected | forbidden,
                    )
                except KeyError:
                    pass


def test_primary_users(root: Path, rng: random.Random) -> None:
    real_home = make_nested_dir(root, rng, "primary home")
    real_home_child = real_home / "sub"
    real_home_child.mkdir()
    home_link = make_symlink_chain(root, real_home, rng, "primary link")
    other_parent = root / "other parent"
    other_home = other_parent / "other home"
    other_home.mkdir(parents=True)
    other_cwd = root / "pu caller cwd"
    other_cwd.mkdir()

    # Cross-directory symlink/.. pairs for agy HOME testing.
    link_to_real_child = other_cwd / "link_to_real_child"
    link_to_real_child.symlink_to(real_home_child)
    link_to_other_child = real_home / "link_to_other_child"
    link_to_other_child.symlink_to(other_home)

    # Shared fake runtime binaries so argv[0] AND /proc/<pid>/exe both carry the runtime name.
    rt_dir = root / "rt-bin"
    env_bin = make_named_bin(rt_dir / "env")
    python_bin = make_named_bin(rt_dir / "python")
    python312_bin = make_named_bin(rt_dir / "python3.12")
    node_bin = make_named_bin(rt_dir / "node")
    nodejs_bin = make_named_bin(rt_dir / "nodejs")
    bun_bin = make_named_bin(rt_dir / "bun")
    deno_bin = make_named_bin(rt_dir / "deno")
    zsh_bin = make_named_bin(rt_dir / "zsh")
    helper_bin = make_named_bin(rt_dir / "unrelated_tool")

    # Pre-create one direct binary for each provider so all 4 run concurrently.
    foreign_dir = root / "foreign-bin"
    provider_bins = {p: make_named_bin(foreign_dir / p) for p in PROVIDERS}

    with ProcPool() as pool:
        foreign_pids: dict[str, int] = {}
        for p in PROVIDERS:
            p_env = base_env(HOME=str(real_home)) if p == "agy" else base_env()
            foreign_pids[p] = pool.spawn_live([str(provider_bins[p]), "60"], cwd=other_cwd, env=p_env)

        for provider in PROVIDERS:
            env_var = ENV_VARS[provider]
            case = root / f"pu {provider}"
            bin_dir = make_nested_dir(case, rng, "bin dir")
            direct_path = make_named_bin(bin_dir / provider)
            py_script = make_py_blocker(case / "py dir" / provider)
            py_decoy = make_py_blocker(case / "py dir" / f"{provider}.py")
            sh_script = make_sh_blocker(case / "sh dir" / provider)
            js_script = case / "js dir" / provider
            js_script.parent.mkdir(parents=True, exist_ok=True)
            js_script.write_text("// stub\n", encoding="utf-8")
            helper_py = make_py_blocker(case / "py dir" / "other_helper.py")
            pre_js = case / "js dir" / "preload.js"
            pre_js.write_text("// preload\n", encoding="utf-8")
            helper_js = case / "js dir" / "helper.js"
            helper_js.write_text("// helper\n", encoding="utf-8")
            md_fifo = make_fifo(case / "docs" / f"{provider}.md")
            exact_fifo = make_fifo(case / "docs" / provider)
            log_file = case / "logs" / f"{provider}.log"
            log_file.parent.mkdir(parents=True, exist_ok=True)
            log_file.write_text("line\n", encoding="utf-8")
            plain_file = case / "logs" / provider
            plain_file.write_text("line\n", encoding="utf-8")
            json_file = case / "logs" / f"{provider}.json"
            json_file.write_text("{}\n", encoding="utf-8")

            match_env = base_env(HOME=str(real_home)) if provider == "agy" else base_env()
            mismatch_env = (
                base_env(HOME=str(other_home))
                if provider == "agy"
                else base_env(**{env_var: str(other_home)})
            )
            empty_env = base_env(**{env_var: ""})

            expected: set[int] = {foreign_pids[provider]}
            forbidden: set[int] = {pid for p, pid in foreign_pids.items() if p != provider}

            # 1) Direct executable (both argv[0] and /proc/<pid>/exe equal <bin_dir>/<provider>).
            expected.add(pool.spawn_live([str(direct_path), "60"], cwd=other_cwd, env=match_env))

            # 2) Live Python invocations (including options with separate and attached values).
            expected.add(
                pool.spawn_live([sys.executable, str(py_script)], cwd=other_cwd, env=match_env, keep_stdin_pipe=True)
            )
            expected.add(
                pool.spawn_live(
                    [sys.executable, "-S", "-u", "-W", "ignore", str(py_script)],
                    cwd=other_cwd,
                    env=match_env,
                    keep_stdin_pipe=True,
                )
            )
            expected.add(
                pool.spawn_live(
                    [sys.executable, "-X", "dev", "-Wignore", str(py_script)],
                    cwd=other_cwd,
                    env=match_env,
                    keep_stdin_pipe=True,
                )
            )
            # Frozen unversioned python & versioned python3.12.
            expected.add(
                pool.spawn_frozen(
                    python_bin,
                    [str(python_bin), "-SW", "ignore", str(py_script)],
                    cwd=other_cwd,
                    env=match_env,
                )
            )
            expected.add(
                pool.spawn_frozen(
                    python312_bin,
                    [str(python312_bin), "-u", str(py_script)],
                    cwd=other_cwd,
                    env=match_env,
                )
            )

            # 3) Live shells using blocking builtin `read -r _` (no exec replacement, no race).
            for argv in (
                ["/bin/bash", "--noprofile", "--norc", str(sh_script)],
                ["/bin/bash", "-O", "extglob", str(sh_script)],
                ["/bin/bash", "+O", "extglob", str(sh_script)],
                ["/bin/bash", "-o", "errexit", str(sh_script)],
                ["/bin/bash", "-e", str(sh_script)],
                ["/bin/bash", "-p", str(sh_script)],
                ["/bin/sh", "-e", str(sh_script)],
                ["/bin/sh", "-p", str(sh_script)],
                ["/bin/dash", "-e", str(sh_script)],
            ):
                expected.add(pool.spawn_live(argv, cwd=other_cwd, env=match_env, keep_stdin_pipe=True))

            # Frozen zsh.
            expected.add(
                pool.spawn_frozen(
                    zsh_bin,
                    [str(zsh_bin), "-f", "-o", "no_rcs", str(sh_script)],
                    cwd=other_cwd,
                    env=match_env,
                )
            )

            # 4) Frozen env & chained env wrappers (stable argv — never replaced!).
            expected.add(
                pool.spawn_frozen(
                    env_bin,
                    [str(env_bin), "FOO=1", str(direct_path)],
                    cwd=other_cwd,
                    env=match_env,
                )
            )
            expected.add(
                pool.spawn_frozen(
                    env_bin,
                    [str(env_bin), "-u", "UNUSED_VAR", "FOO=1", "BAR=2", str(env_bin), "BAZ=3", str(direct_path)],
                    cwd=other_cwd,
                    env=match_env,
                )
            )
            expected.add(
                pool.spawn_frozen(
                    env_bin,
                    [
                        str(env_bin),
                        "-u",
                        "UNUSED_VAR",
                        "--chdir",
                        str(other_cwd),
                        "FOO=1",
                        "/bin/bash",
                        "-O",
                        "extglob",
                        str(sh_script),
                    ],
                    cwd=other_cwd,
                    env=match_env,
                )
            )
            expected.add(
                pool.spawn_frozen(
                    env_bin,
                    [
                        str(env_bin),
                        "-C",
                        str(other_cwd),
                        "--unset=UNUSED_VAR",
                        "FOO=1",
                        sys.executable,
                        "-W",
                        "ignore",
                        str(py_script),
                    ],
                    cwd=other_cwd,
                    env=match_env,
                )
            )

            # 5) Frozen JS runtimes (node, nodejs, bun, deno).
            expected.add(
                pool.spawn_frozen(
                    node_bin,
                    [str(node_bin), "--max-old-space-size=512", "--require", str(pre_js), str(js_script)],
                    cwd=other_cwd,
                    env=match_env,
                )
            )
            expected.add(
                pool.spawn_frozen(
                    node_bin,
                    [str(node_bin), "-r", str(pre_js), str(js_script)],
                    cwd=other_cwd,
                    env=match_env,
                )
            )
            expected.add(
                pool.spawn_frozen(
                    node_bin,
                    [str(node_bin), "--inspect", str(js_script)],
                    cwd=other_cwd,
                    env=match_env,
                )
            )
            expected.add(
                pool.spawn_frozen(
                    nodejs_bin,
                    [str(nodejs_bin), "--max-old-space-size=512", str(js_script)],
                    cwd=other_cwd,
                    env=match_env,
                )
            )
            expected.add(
                pool.spawn_frozen(
                    bun_bin,
                    [str(bun_bin), "--preload", str(pre_js), str(js_script)],
                    cwd=other_cwd,
                    env=match_env,
                )
            )
            expected.add(
                pool.spawn_frozen(
                    bun_bin,
                    [str(bun_bin), "-c", "bunfig.toml", str(js_script)],
                    cwd=other_cwd,
                    env=match_env,
                )
            )
            expected.add(
                pool.spawn_frozen(
                    deno_bin,
                    [str(deno_bin), "run", "--allow-all", "--config", "deno.json", str(js_script)],
                    cwd=other_cwd,
                    env=match_env,
                )
            )
            expected.add(
                pool.spawn_frozen(
                    deno_bin,
                    [str(deno_bin), "run", "-c", "deno.json", str(js_script)],
                    cwd=other_cwd,
                    env=match_env,
                )
            )

            # 6) Provider-specific HOME / home_env rules.
            if provider == "agy":
                # Trailing slash.
                expected.add(
                    pool.spawn_live(
                        [sys.executable, "-S", str(py_script)],
                        cwd=other_cwd,
                        env=base_env(HOME=f"{real_home}/"),
                        keep_stdin_pipe=True,
                    )
                )
                # Multi-hop symlink.
                expected.add(
                    pool.spawn_live(
                        [sys.executable, "-S", str(py_script)],
                        cwd=other_cwd,
                        env=base_env(HOME=str(home_link)),
                        keep_stdin_pipe=True,
                    )
                )
                # Relative HOME="." from real_home while caller is elsewhere.
                expected.add(
                    pool.spawn_live(
                        [sys.executable, "-S", str(py_script)],
                        cwd=real_home,
                        env=base_env(HOME="."),
                        keep_stdin_pipe=True,
                    )
                )
                # symlink/.. resolving to real_home.
                expected.add(
                    pool.spawn_live(
                        [sys.executable, "-S", str(py_script)],
                        cwd=other_cwd,
                        env=base_env(HOME=f"{link_to_real_child}/.."),
                        keep_stdin_pipe=True,
                    )
                )
                # Unset HOME matches agy primary!
                expected.add(
                    pool.spawn_live(
                        [sys.executable, "-S", str(py_script)],
                        cwd=other_cwd,
                        env=base_env(),
                        keep_stdin_pipe=True,
                    )
                )
                # Empty HOME must NOT match agy primary.
                forbidden.add(
                    pool.spawn_live(
                        [sys.executable, "-S", str(py_script)],
                        cwd=real_home,
                        env=empty_env,
                        keep_stdin_pipe=True,
                    )
                )
                # Relative HOME="." pointing elsewhere (even when caller cwd IS real_home!).
                forbidden.add(
                    pool.spawn_live(
                        [sys.executable, "-S", str(py_script)],
                        cwd=other_home,
                        env=base_env(HOME="."),
                        keep_stdin_pipe=True,
                    )
                )
                # symlink/.. escaping real_home to other_parent.
                forbidden.add(
                    pool.spawn_live(
                        [sys.executable, "-S", str(py_script)],
                        cwd=other_cwd,
                        env=base_env(HOME=f"{link_to_other_child}/.."),
                        keep_stdin_pipe=True,
                    )
                )
            else:
                # Empty provider home env var still runs as primary for claude/codex/grok.
                expected.add(
                    pool.spawn_live(
                        [sys.executable, "-S", str(py_script)],
                        cwd=other_home,
                        env=empty_env,
                        keep_stdin_pipe=True,
                    )
                )

            # 7) Negatives: non-primary env var, executable .py decoy, readers, inline eval/code.
            forbidden.add(
                pool.spawn_live(
                    [sys.executable, "-S", str(py_script)],
                    cwd=other_cwd,
                    env=mismatch_env,
                    keep_stdin_pipe=True,
                )
            )
            # Executable <provider>.py decoy (stem matches, exact basename does NOT!).
            forbidden.add(
                pool.spawn_live(
                    [sys.executable, str(py_decoy)],
                    cwd=other_cwd,
                    env=match_env,
                    keep_stdin_pipe=True,
                )
            )
            forbidden.add(pool.spawn_live(["/bin/cat", str(md_fifo)], cwd=other_cwd, env=match_env))
            forbidden.add(pool.spawn_live(["/bin/cat", str(exact_fifo)], cwd=other_cwd, env=match_env))
            forbidden.add(pool.spawn_live(["/usr/bin/tail", "-f", str(log_file)], cwd=other_cwd, env=match_env))
            forbidden.add(pool.spawn_live(["/usr/bin/tail", "-f", str(plain_file)], cwd=other_cwd, env=match_env))
            # Live inline code flags for Python and shells.
            forbidden.add(
                pool.spawn_live(
                    [sys.executable, "-c", "import sys; sys.stdin.readline()", str(json_file)],
                    cwd=other_cwd,
                    env=match_env,
                    keep_stdin_pipe=True,
                )
            )
            forbidden.add(
                pool.spawn_live(
                    [sys.executable, "-cimport sys; sys.stdin.readline()", str(plain_file)],
                    cwd=other_cwd,
                    env=match_env,
                    keep_stdin_pipe=True,
                )
            )
            forbidden.add(
                pool.spawn_frozen(
                    python_bin,
                    [str(python_bin), "-m", provider, str(plain_file)],
                    cwd=other_cwd,
                    env=match_env,
                )
            )
            forbidden.add(
                pool.spawn_frozen(
                    python_bin,
                    [str(python_bin), f"-m{provider}"],
                    cwd=other_cwd,
                    env=match_env,
                )
            )
            forbidden.add(
                pool.spawn_live(
                    ["/bin/bash", "-c", "read -r _", "--", str(plain_file)],
                    cwd=other_cwd,
                    env=match_env,
                    keep_stdin_pipe=True,
                )
            )
            forbidden.add(
                pool.spawn_live(
                    ["/bin/bash", "-ec", "read -r _", str(plain_file)],
                    cwd=other_cwd,
                    env=match_env,
                    keep_stdin_pipe=True,
                )
            )
            forbidden.add(
                pool.spawn_live(
                    ["/bin/bash", "-O", "extglob", "-c", "read -r _", "--", str(plain_file)],
                    cwd=other_cwd,
                    env=match_env,
                    keep_stdin_pipe=True,
                )
            )
            forbidden.add(
                pool.spawn_live(
                    ["/bin/bash", "-s", str(plain_file)],
                    cwd=other_cwd,
                    env=match_env,
                    keep_stdin_pipe=True,
                )
            )
            # Another script or tool receiving provider-named path as an argument.
            forbidden.add(
                pool.spawn_live(
                    [sys.executable, str(helper_py), str(plain_file)],
                    cwd=other_cwd,
                    env=match_env,
                    keep_stdin_pipe=True,
                )
            )
            forbidden.add(
                pool.spawn_frozen(
                    env_bin,
                    [str(env_bin), "FOO=1", str(helper_bin), str(plain_file)],
                    cwd=other_cwd,
                    env=match_env,
                )
            )
            forbidden.add(
                pool.spawn_frozen(
                    env_bin,
                    [str(env_bin), "-u", str(direct_path), str(helper_bin)],
                    cwd=other_cwd,
                    env=match_env,
                )
            )
            # JS inline eval/print & -r module decoys.
            for argv in (
                [str(node_bin), "--eval=console.log(1)", str(plain_file)],
                [str(node_bin), "--print=1", str(plain_file)],
                [str(node_bin), "-e", "console.log(1)", str(plain_file)],
                [str(node_bin), "-econsole.log(1)", str(plain_file)],
                [str(node_bin), "-p", "1", str(plain_file)],
                [str(node_bin), "-p1", str(plain_file)],
                [str(node_bin), "-r", str(plain_file), str(helper_js)],
                [str(bun_bin), "--eval=1", str(plain_file)],
                [str(bun_bin), "-e", "1", str(plain_file)],
                [str(bun_bin), "--print=1", str(plain_file)],
                [str(deno_bin), "eval", "console.log(1)", str(plain_file)],
                [str(env_bin), "FOO=1", str(node_bin), "--eval=console.log(1)", str(plain_file)],
            ):
                forbidden.add(pool.spawn_frozen(env_bin if argv[0] == str(env_bin) else Path(argv[0]), argv, cwd=other_cwd, env=match_env))

            _, got = call_candidate(
                "primary_users",
                [provider],
                cwd=other_cwd,
                env=match_env,
            )
            assert_exact_pids(
                f"primary_users({provider})",
                got,
                expected=expected,
                forbidden=forbidden,
            )

            if provider == "agy":
                # Caller HOME is a symlink pointing to real_home.
                _, got_sym = call_candidate(
                    "primary_users",
                    ["agy"],
                    cwd=other_cwd,
                    env=base_env(HOME=str(home_link)),
                )
                assert_exact_pids(
                    "primary_users(agy, caller HOME=symlink)",
                    got_sym,
                    expected=expected,
                    forbidden=forbidden,
                )

                # Unreadable /proc/<pid>/environ check as nobody.
                if os.geteuid() == 0:
                    try:
                        pwd.getpwnam("nobody")
                        _, got_unreadable = call_candidate(
                            "primary_users",
                            ["agy"],
                            cwd=Path("/"),
                            env=base_env(HOME=str(real_home)),
                            drop_nobody=True,
                        )
                        assert_exact_pids(
                            "primary_users(agy, unreadable /proc as nobody)",
                            got_unreadable,
                            expected=set(),
                            forbidden=expected | forbidden,
                        )
                    except KeyError:
                        pass


def run_cli(
    args: list[str],
    *,
    cwd: Path,
    home: Path,
    state_home: Path,
    extra_path: Path | None = None,
    direct: bool = False,
) -> subprocess.CompletedProcess[str]:
    path = os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin")
    if extra_path is not None:
        path = f"{extra_path}:{path}"
    env = {
        "PATH": path,
        "HOME": str(home),
        "XDG_STATE_HOME": str(state_home),
    }
    cmd = [str(TARGET), *args] if direct else [sys.executable, str(TARGET), *args]
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
    )


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_cli_codex(root: Path) -> None:
    case = root / "cli codex"
    home = case / "home"
    state_home = case / "state"
    other_cwd = case / "elsewhere"
    for d in (home / ".codex", state_home, other_cwd):
        d.mkdir(parents=True, exist_ok=True)

    work_home = state_home / "omarchy" / "agents" / "accounts" / "codex" / "work"
    work_home.mkdir(parents=True, exist_ok=True)
    (home / ".codex" / "auth.json").write_text(json.dumps({"token": "p"}), encoding="utf-8")
    (work_home / "auth.json").write_text(json.dumps({"token": "w"}), encoding="utf-8")
    reg_path = state_home / "omarchy" / "agents" / "accounts" / "codex.json"
    write_json(
        reg_path,
        {
            "active": "primary",
            "threshold": 95,
            "held": "",
            "alert": "",
            "accounts": [
                {"id": "primary", "label": "Primary", "primary": True, "home": ""},
                {"id": "work", "label": "Work", "primary": False, "home": str(work_home)},
            ],
        },
    )

    env_bin = make_named_bin(case / "rt" / "env")
    py_codex = make_py_blocker(case / "bin" / "codex")
    md_fifo = make_fifo(case / "docs" / "codex.md")
    log_file = case / "docs" / "codex.log"
    log_file.write_text("hi\n", encoding="utf-8")

    with ProcPool() as pool:
        # 1) Relative CODEX_HOME=. holder must block `remove codex work` (and leave registry/dir intact).
        holder = pool.spawn_live(["/bin/sleep", "60"], cwd=work_home, env=base_env(CODEX_HOME="."))
        res = run_cli(["remove", "codex", "work"], cwd=other_cwd, home=home, state_home=state_home, direct=True)
        if res.returncode == 0:
            raise AssertionError("CLI codex remove work succeeded despite relative CODEX_HOME=. holder")
        if not work_home.exists() or "work" not in [a["id"] for a in read_json(reg_path)["accounts"]]:
            raise AssertionError("CLI codex remove work mutated registry/filesystem despite refusal")
        pool.kill(holder)

        # 2) Frozen wrapped primary codex must block `remove codex primary` (and leave registry intact).
        prim = pool.spawn_frozen(
            env_bin,
            [str(env_bin), "FOO=1", sys.executable, "-S", str(py_codex)],
            cwd=other_cwd,
            env=base_env(HOME=str(home)),
        )
        res = run_cli(["remove", "codex", "primary"], cwd=other_cwd, home=home, state_home=state_home)
        if res.returncode == 0:
            raise AssertionError("CLI codex remove primary succeeded despite wrapped primary holder")
        if "primary" not in [a["id"] for a in read_json(reg_path)["accounts"]]:
            raise AssertionError("CLI codex remove primary mutated registry despite refusal")
        pool.kill(prim)

        # 3) Empty CODEX_HOME="" and unrelated readers must NOT block `remove codex primary`.
        pool.spawn_live(["/bin/sleep", "60"], cwd=work_home, env=base_env(CODEX_HOME=""))
        pool.spawn_live(["/bin/cat", str(md_fifo)], cwd=other_cwd, env=base_env(HOME=str(home)))
        pool.spawn_live(["/usr/bin/tail", "-f", str(log_file)], cwd=other_cwd, env=base_env(HOME=str(home)))
        pool.spawn_live(
            [sys.executable, "-c", "import sys; sys.stdin.readline()", str(log_file)],
            cwd=other_cwd,
            env=base_env(HOME=str(home)),
            keep_stdin_pipe=True,
        )
        res_p = run_cli(["remove", "codex", "primary"], cwd=work_home, home=home, state_home=state_home)
        if res_p.returncode != 0:
            raise AssertionError(
                f"CLI codex remove primary falsely blocked (rc={res_p.returncode}): {res_p.stderr.strip()}"
            )
        reg_after_p = read_json(reg_path)
        if [a["id"] for a in reg_after_p["accounts"]] != ["work"]:
            raise AssertionError(f"CLI codex remove primary did not update accounts: {reg_after_p}")
        if not reg_after_p["accounts"][0].get("primary") or reg_after_p.get("active") != "work":
            raise AssertionError(f"CLI codex remove primary did not promote work: {reg_after_p}")
        if work_home.exists():
            raise AssertionError("CLI codex remove primary did not delete old work home after promoting")
        if json.loads((home / ".codex" / "auth.json").read_text(encoding="utf-8")) != {"token": "w"}:
            raise AssertionError("CLI codex remove primary did not copy promoted auth.json into primary home")

    # 4) Also verify successful non-primary `remove codex work` removes registry entry and directory.
    work2_home = state_home / "omarchy" / "agents" / "accounts" / "codex" / "work2"
    work2_home.mkdir(parents=True, exist_ok=True)
    (work2_home / "auth.json").write_text(json.dumps({"token": "w2"}), encoding="utf-8")
    write_json(
        reg_path,
        {
            "active": "primary",
            "threshold": 95,
            "held": "",
            "alert": "",
            "accounts": [
                {"id": "primary", "label": "Primary", "primary": True, "home": ""},
                {"id": "work2", "label": "Work2", "primary": False, "home": str(work2_home)},
            ],
        },
    )
    with ProcPool() as pool:
        pool.spawn_live(["/bin/sleep", "60"], cwd=work2_home, env=base_env(CODEX_HOME=""))
        res_w = run_cli(["remove", "codex", "work2"], cwd=work2_home, home=home, state_home=state_home)
        if res_w.returncode != 0:
            raise AssertionError(
                f"CLI codex remove work2 falsely blocked (rc={res_w.returncode}): {res_w.stderr.strip()}"
            )
        reg_after_w = read_json(reg_path)
        if [a["id"] for a in reg_after_w["accounts"]] != ["primary"]:
            raise AssertionError(f"CLI codex remove work2 did not update registry: {reg_after_w}")
        if work2_home.exists():
            raise AssertionError("CLI codex remove work2 did not delete work2_home")


def test_cli_agy(root: Path) -> None:
    case = root / "cli agy"
    home = case / "home"
    home_link = case / "home-link"
    state_home = case / "state"
    other_cwd = case / "elsewhere"
    stub_bin = case / "stub-bin"
    for d in (home / ".gemini" / "antigravity-cli", state_home, other_cwd, stub_bin):
        d.mkdir(parents=True, exist_ok=True)
    home_link.symlink_to(home)

    keyring_file = case / "stub-keyring.json"
    secret_tool = stub_bin / "secret-tool"
    secret_tool.write_text(
        f"""#!/usr/bin/env python3
import json, sys
from pathlib import Path

db = Path({str(keyring_file)!r})
data = json.loads(db.read_text()) if db.exists() else {{}}
args = sys.argv[1:]
cmd = args[0] if args else ""
user = args[args.index("username") + 1] if "username" in args else ""
if cmd == "lookup":
    if user in data:
        sys.stdout.write(data[user])
        sys.exit(0)
    sys.exit(1)
if cmd == "store":
    data[user] = sys.stdin.read()
    db.write_text(json.dumps(data))
    sys.exit(0)
if cmd == "clear":
    data.pop(user, None)
    db.write_text(json.dumps(data))
    sys.exit(0)
sys.exit(1)
""",
        encoding="utf-8",
    )
    secret_tool.chmod(0o755)

    work_home = state_home / "omarchy" / "agents" / "accounts" / "agy" / "work"
    (work_home / ".gemini" / "antigravity-cli").mkdir(parents=True, exist_ok=True)
    token_rel = Path(".gemini") / "antigravity-cli" / "antigravity-oauth-token"
    (home / token_rel).write_text(
        json.dumps({"id_token_email": "p@example.com", "refresh_token": "rt-primary"}),
        encoding="utf-8",
    )
    (work_home / token_rel).write_text(
        json.dumps({"id_token_email": "w@example.com", "refresh_token": "rt-work"}),
        encoding="utf-8",
    )
    reg_path = state_home / "omarchy" / "agents" / "accounts" / "agy.json"
    write_json(
        reg_path,
        {
            "active": "primary",
            "seated": "primary",
            "threshold": 95,
            "held": "",
            "alert": "",
            "accounts": [
                {"id": "primary", "label": "Primary", "primary": True, "home": "", "accountId": "p@example.com"},
                {"id": "work", "label": "Work", "primary": False, "home": str(work_home), "accountId": "w@example.com"},
            ],
        },
    )

    py_agy = make_py_blocker(case / "bin" / "agy")
    log_file = case / "docs" / "agy.log"
    log_file.parent.mkdir(parents=True, exist_ok=True)
    log_file.write_text("log\n", encoding="utf-8")

    with ProcPool() as pool:
        # 1) Live agy launched with python3 -S and symlinked HOME with trailing slash.
        holder = pool.spawn_live(
            [sys.executable, "-S", str(py_agy)],
            cwd=other_cwd,
            env=base_env(HOME=f"{home_link}/"),
            keep_stdin_pipe=True,
        )
        res_use = run_cli(["use", "agy", "work"], cwd=other_cwd, home=home, state_home=state_home, extra_path=stub_bin)
        if res_use.returncode != 0:
            raise AssertionError(f"CLI agy use work failed (rc={res_use.returncode}): {res_use.stderr.strip()}")
        payload = json.loads(res_use.stdout)
        if payload.get("staying") is not True or payload.get("moved") is not True:
            raise AssertionError(f"CLI agy use work expected staying=true, moved=true, got {payload}")
        if read_json(reg_path).get("seated") != "work":
            raise AssertionError(f"CLI agy use work did not update seated in registry: {read_json(reg_path)}")

        res_rm = run_cli(["remove", "agy", "work"], cwd=other_cwd, home=home, state_home=state_home, extra_path=stub_bin)
        if res_rm.returncode == 0:
            raise AssertionError("CLI agy remove work succeeded despite live symlink-HOME agy process")
        if not work_home.exists() or "work" not in [a["id"] for a in read_json(reg_path)["accounts"]]:
            raise AssertionError("CLI agy remove work mutated registry/filesystem despite refusal")
        pool.kill(holder)

        # 2) Only unrelated readers & empty HOME running: staying=false and remove succeeds.
        pool.spawn_live(["/usr/bin/tail", "-f", str(log_file)], cwd=other_cwd, env=base_env(HOME=str(home)))
        pool.spawn_live(
            [sys.executable, "-c", "import sys; sys.stdin.readline()", str(log_file)],
            cwd=other_cwd,
            env=base_env(HOME=str(home)),
            keep_stdin_pipe=True,
        )
        pool.spawn_live(
            [sys.executable, "-S", str(py_agy)],
            cwd=home,
            env=base_env(HOME=""),
            keep_stdin_pipe=True,
        )
        res_use2 = run_cli(["use", "agy", "primary"], cwd=other_cwd, home=home, state_home=state_home, extra_path=stub_bin)
        if res_use2.returncode != 0:
            raise AssertionError(f"CLI agy use primary failed (rc={res_use2.returncode}): {res_use2.stderr.strip()}")
        payload2 = json.loads(res_use2.stdout)
        if payload2.get("staying") is not False or payload2.get("moved") is not True:
            raise AssertionError(f"CLI agy use primary expected staying=false, moved=true, got {payload2}")
        if read_json(reg_path).get("seated") != "primary":
            raise AssertionError(f"CLI agy use primary did not update seated in registry: {read_json(reg_path)}")

        res_rm2 = run_cli(["remove", "agy", "work"], cwd=other_cwd, home=home, state_home=state_home, extra_path=stub_bin)
        if res_rm2.returncode != 0:
            raise AssertionError(
                f"CLI agy remove work falsely blocked (rc={res_rm2.returncode}): {res_rm2.stderr.strip()}"
            )
        reg_after = read_json(reg_path)
        if [a["id"] for a in reg_after["accounts"]] != ["primary"]:
            raise AssertionError(f"CLI agy remove work did not update registry: {reg_after}")
        if work_home.exists():
            raise AssertionError("CLI agy remove work did not delete work_home")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sentinel-file", type=Path, default=None)
    parser.add_argument("--sentinel", type=str, default=None)
    args = parser.parse_args()

    rng = random.Random(20261224)
    with tempfile.TemporaryDirectory(prefix="omarchy-proc-check-") as tmp:
        root = Path(tmp)
        test_home_users(root, rng)
        test_primary_users(root, rng)
        test_cli_codex(root)
        test_cli_agy(root)

    if args.sentinel_file is not None and args.sentinel is not None:
        args.sentinel_file.write_text(args.sentinel, encoding="utf-8")
    print("PASS: all proc matching and CLI checks succeeded")


if __name__ == "__main__":
    main()
