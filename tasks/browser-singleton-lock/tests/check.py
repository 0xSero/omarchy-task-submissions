"""Separate, offline verifier for migration 1786643346 (stale browser locks)."""

import json
import os
import random
import shutil
import signal
import socket
import subprocess
import tempfile
import time
from pathlib import Path

MIGRATE = "/app/bin/omarchy-migrate"
MIGRATION_SCRIPT = "/app/omarchy/migrations/1786643346.sh"
MOCK_BROWSERS_DIR = Path("/usr/local/lib/mock-browsers")
MOCK_BROWSER_PY = "/usr/local/lib/mock-browser.py"

PINNED_ID = "fngmhnnpilhplaeedifhccceomclgfbg"
LEGACY_IDS = [
    "abcdefghijklmnopabcdefghijklmnop",
    "bcdefghijklmnopabcdefghijklmnopa",
    "cdefghijklmnopabcdefghijklmnopab",
    "defghijklmnopabcdefghijklmnopabc",
]

BROWSERS = [
    ("chromium", ".config/chromium"),
    ("chrome", ".config/google-chrome"),
    ("brave", ".config/BraveSoftware/Brave-Browser"),
    ("vivaldi-bin", ".config/vivaldi"),
    ("msedge", ".config/microsoft-edge"),
    ("opera", ".config/opera"),
    ("helium", ".config/helium"),
]

WORK = Path("/logs/verifier/cases")


def make_prefs(
    ext_id: str | None,
    profile_name: str = "Default",
    shortcut_key: str = "linux:Alt+Shift+L",
    extra_cmd_id: str = "pppppppppppppppppppppppppppppppp",
) -> dict:
    commands = {
        "linux:Ctrl+Shift+Y": {
            "command_name": "toggle-notes",
            "extension": extra_cmd_id,
            "global": False,
        }
    }
    if ext_id is not None:
        commands[shortcut_key] = {
            "command_name": "copy-url",
            "extension": ext_id,
            "global": False,
        }
    return {
        "extensions": {"commands": commands},
        "profile": {"name": profile_name},
        "custom_flag": {"keep": True, "count": 42},
    }


def write_json(path: Path, data: dict) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2) + "\n"
    path.write_text(text)
    return text


def read_json(path: Path) -> dict:
    return json.loads(path.read_text())


def dead_pid() -> int:
    """Spawn and reap a trivial process so its PID is guaranteed dead."""
    p = subprocess.Popen(["/bin/true"])
    p.wait()
    return p.pid


class Case:
    def __init__(self, name: str, hostname: str | None = "omarchy-workstation-01"):
        self.name = name
        self.dir = WORK / name
        if self.dir.exists():
            shutil.rmtree(self.dir)
        self.home = self.dir / "home"
        self.home.mkdir(parents=True)
        self.hostname = hostname
        self.effective_hostname = hostname if hostname is not None else socket.gethostname()
        self.confirm_log = self.dir / "confirm.log"
        self.confirm_plan = self.dir / "confirm.plan"
        self.procs: list[subprocess.Popen] = []
        self.temp_dirs: list[Path] = []

    def browser_dir(self, rel_path: str) -> Path:
        d = self.home / rel_path
        d.mkdir(parents=True, exist_ok=True)
        return d

    def add_profile(
        self,
        rel_path: str,
        profile_dir: str,
        ext_id: str | None,
        shortcut_key: str = "linux:Alt+Shift+L",
    ) -> tuple[Path, str]:
        prefs = self.browser_dir(rel_path) / profile_dir / "Preferences"
        raw = write_json(prefs, make_prefs(ext_id, profile_name=profile_dir, shortcut_key=shortcut_key))
        return prefs, raw

    def add_stale_lock(
        self,
        rel_path: str,
        pid: int | None = None,
        host: str | None = None,
        with_dangling_socket: bool = True,
        with_unconnected_socket: bool = False,
    ) -> Path:
        bdir = self.browser_dir(rel_path)
        lock_host = self.effective_hostname if host is None else host
        lock_pid = dead_pid() if pid is None else pid
        lock = bdir / "SingletonLock"
        if lock.exists() or lock.is_symlink():
            lock.unlink()
        os.symlink(f"{lock_host}-{lock_pid}", lock)
        cookie = bdir / "SingletonCookie"
        if cookie.exists() or cookie.is_symlink():
            cookie.unlink()
        os.symlink("8472910465192837461", cookie)

        sock = bdir / "SingletonSocket"
        if sock.exists() or sock.is_symlink():
            sock.unlink()
        if with_unconnected_socket:
            sdir = Path(tempfile.mkdtemp(prefix="omarchy-dead-sock-"))
            self.temp_dirs.append(sdir)
            spath = sdir / "SingletonSocket"
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.bind(str(spath))
            s.close()  # Bound socket left behind with no listener
            os.symlink(str(spath), sock)
        elif with_dangling_socket:
            os.symlink("/tmp/omarchy-nonexistent-browser-sock/SingletonSocket", sock)
        return lock

    def start_live_browser(self, binary_name: str, rel_path: str) -> subprocess.Popen:
        bdir = self.browser_dir(rel_path)
        ready = self.dir / f"ready-{binary_name}-{len(self.procs)}"
        binary = str(MOCK_BROWSERS_DIR / binary_name)
        proc = subprocess.Popen(
            [
                binary,
                MOCK_BROWSER_PY,
                f"--user-data-dir={bdir}",
                f"--hostname={self.effective_hostname}",
                f"--ready-file={ready}",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.procs.append(proc)
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            if ready.exists():
                return proc
            if proc.poll() is not None:
                raise AssertionError(f"{self.name}: mock browser {binary_name} exited early ({proc.returncode})")
            time.sleep(0.02)
        raise AssertionError(f"{self.name}: mock browser {binary_name} did not become ready")

    def spawn_background(self, argv: list[str]) -> subprocess.Popen:
        proc = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.procs.append(proc)
        return proc

    def spawn_zombie_browser(self, binary_name: str) -> subprocess.Popen:
        binary = str(MOCK_BROWSERS_DIR / binary_name)
        proc = subprocess.Popen([binary, "-c", "pass"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.procs.append(proc)
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            stat_path = Path(f"/proc/{proc.pid}/stat")
            if stat_path.exists():
                stat_text = stat_path.read_text()
                state = stat_text.rsplit(") ", 1)[1].split(" ", 1)[0]
                if state == "Z":
                    return proc
            time.sleep(0.02)
        raise AssertionError(f"{self.name}: child {proc.pid} did not become a zombie")

    def run(
        self,
        plan: list[str],
        cmd: list[str] | None = None,
        timeout: float = 15.0,
    ) -> subprocess.CompletedProcess:
        self.confirm_log.write_text("")
        self.confirm_plan.write_text("".join(f"{line}\n" for line in plan))
        idx_file = Path(f"{self.confirm_plan}.idx")
        if idx_file.exists():
            idx_file.unlink()
        env = {
            "HOME": str(self.home),
            "OMARCHY_PATH": "/app/omarchy",
            "PATH": "/app/bin:/usr/local/bin:/usr/local/sbin:/usr/bin:/bin",
            "MIGRATE_CONFIRM_LOG": str(self.confirm_log),
            "MIGRATE_CONFIRM_PLAN": str(self.confirm_plan),
            "LANG": "C.UTF-8",
        }
        if self.hostname is not None:
            env["OMARCHY_HOSTNAME"] = self.hostname
        target = cmd if cmd is not None else [MIGRATE]
        return subprocess.run(
            target,
            env=env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            timeout=timeout,
        )

    def confirm_count(self) -> int:
        if not self.confirm_log.exists():
            return 0
        lines = [line for line in self.confirm_log.read_text().splitlines() if line.strip()]
        return len(lines)

    def migration_marked_done(self) -> bool:
        return (self.home / ".local/state/omarchy/migrations/1786643346.sh").is_file()

    def close(self) -> None:
        for proc in self.procs:
            if proc.poll() is None:
                try:
                    proc.terminate()
                    proc.wait(timeout=2)
                except (ProcessLookupError, subprocess.TimeoutExpired):
                    try:
                        proc.kill()
                        proc.wait(timeout=2)
                    except ProcessLookupError:
                        pass
            else:
                try:
                    proc.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    pass
        for tdir in self.temp_dirs:
            shutil.rmtree(tdir, ignore_errors=True)


def assert_repaired(case_name: str, prefs_path: Path, shortcut_key: str = "linux:Alt+Shift+L") -> None:
    data = read_json(prefs_path)
    cmds = data["extensions"]["commands"]
    assert cmds[shortcut_key]["extension"] == PINNED_ID, (
        f"{case_name}: {prefs_path} copy-url extension is {cmds[shortcut_key]['extension']!r}, expected {PINNED_ID!r}"
    )
    assert cmds["linux:Ctrl+Shift+Y"]["command_name"] == "toggle-notes", (
        f"{case_name}: unrelated command clobbered in {prefs_path}"
    )
    assert data["custom_flag"] == {"keep": True, "count": 42}, (
        f"{case_name}: unrelated settings clobbered in {prefs_path}"
    )


def test_stale_dead_pid_and_socket_default_host() -> None:
    case = Case("stale-default-host", hostname=None)
    try:
        p1, _ = case.add_profile(".config/chromium", "Default", LEGACY_IDS[0])
        p2, _ = case.add_profile(".config/chromium", "Profile 1", LEGACY_IDS[1])
        p3, _ = case.add_profile(".config/chromium", "Work Profile", LEGACY_IDS[2])
        case.add_stale_lock(".config/chromium", with_dangling_socket=True)

        # Simulate a real SIGKILL crash on google-chrome leaving an unconnected socket
        p4, _ = case.add_profile(".config/google-chrome", "Default", LEGACY_IDS[3])
        crashed = case.start_live_browser("chrome", ".config/google-chrome")
        crashed.kill()
        crashed.wait()

        res = case.run(plan=["no"])
        assert res.returncode == 0, f"{case.name}: exited {res.returncode}: {res.stderr}"
        assert case.confirm_count() == 0, f"{case.name}: prompted {case.confirm_count()} times for stale locks"
        assert case.migration_marked_done(), f"{case.name}: migration was not marked done"
        for p in (p1, p2, p3, p4):
            assert_repaired(case.name, p)
        print(f"PASS {case.name}")
    finally:
        case.close()


def test_hyphenated_hostname() -> None:
    # Stale lock with multi-hyphen local hostname
    case = Case("hyphenated-host-stale", hostname="omarchy-dev-box-01")
    try:
        p1, _ = case.add_profile(".config/chromium", "Default", LEGACY_IDS[0])
        case.add_stale_lock(".config/chromium", with_unconnected_socket=True)
        res = case.run(plan=["no"])
        assert res.returncode == 0, f"{case.name}: exited {res.returncode}: {res.stderr}"
        assert case.confirm_count() == 0, f"{case.name}: prompted on stale hyphenated-host lock"
        assert case.migration_marked_done()
        assert_repaired(case.name, p1)
        print(f"PASS {case.name}")
    finally:
        case.close()

    # Live lock with multi-hyphen local hostname
    case = Case("hyphenated-host-live", hostname="omarchy-dev-box-01")
    try:
        p1, _ = case.add_profile(".config/chromium", "Profile 1", LEGACY_IDS[0])
        proc = case.start_live_browser("chromium", ".config/chromium")
        res = case.run(plan=[f"close:{proc.pid}"])
        assert res.returncode == 0, f"{case.name}: exited {res.returncode}: {res.stderr}"
        assert case.confirm_count() == 1, f"{case.name}: expected 1 prompt, got {case.confirm_count()}"
        assert case.migration_marked_done()
        assert_repaired(case.name, p1)
        print(f"PASS {case.name}")
    finally:
        case.close()


def test_pid_reuse_and_browser_name_in_args() -> None:
    case = Case("pid-reuse", hostname="omarchy-workstation-01")
    try:
        sleeper = case.spawn_background(["/bin/sleep", "60"])
        decoy = case.spawn_background([
            "python3", "-c", "import time; time.sleep(60)",
            "--note", "chromium", "--topic", "brave", "--ref", "google-chrome",
        ])
        p1, _ = case.add_profile(".config/chromium", "Default", LEGACY_IDS[0])
        case.add_stale_lock(".config/chromium", pid=sleeper.pid, with_unconnected_socket=True)

        p2, _ = case.add_profile(".config/BraveSoftware/Brave-Browser", "Profile 1", LEGACY_IDS[1])
        case.add_stale_lock(".config/BraveSoftware/Brave-Browser", pid=decoy.pid, with_dangling_socket=True)

        res = case.run(plan=["no"])
        assert res.returncode == 0, f"{case.name}: exited {res.returncode}: {res.stderr}"
        assert case.confirm_count() == 0, f"{case.name}: PID reuse / decoy args falsely triggered prompt"
        assert case.migration_marked_done()
        assert_repaired(case.name, p1)
        assert_repaired(case.name, p2)
        print(f"PASS {case.name}")
    finally:
        case.close()


def test_zombie_browser_process() -> None:
    case = Case("zombie-browser", hostname="omarchy-workstation-01")
    try:
        zombie = case.spawn_zombie_browser("chromium")
        p1, _ = case.add_profile(".config/chromium", "Default", LEGACY_IDS[0])
        case.add_stale_lock(".config/chromium", pid=zombie.pid, with_unconnected_socket=True)

        res = case.run(plan=["no"])
        assert res.returncode == 0, f"{case.name}: exited {res.returncode}: {res.stderr}"
        assert case.confirm_count() == 0, f"{case.name}: zombie browser PID falsely triggered prompt"
        assert case.migration_marked_done()
        assert_repaired(case.name, p1)
        print(f"PASS {case.name}")
    finally:
        case.close()


def test_stale_socket_only() -> None:
    case = Case("stale-socket-only", hostname="omarchy-workstation-01")
    try:
        p1, _ = case.add_profile(".config/vivaldi", "Default", LEGACY_IDS[0])
        bdir = case.browser_dir(".config/vivaldi")
        sdir = Path(tempfile.mkdtemp(prefix="omarchy-sockonly-"))
        case.temp_dirs.append(sdir)
        spath = sdir / "SingletonSocket"
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.bind(str(spath))
        s.close()
        os.symlink(str(spath), bdir / "SingletonSocket")
        os.symlink("111222333444", bdir / "SingletonCookie")

        res = case.run(plan=["no"])
        assert res.returncode == 0, f"{case.name}: exited {res.returncode}: {res.stderr}"
        assert case.confirm_count() == 0, f"{case.name}: stale socket alone triggered prompt"
        assert case.migration_marked_done()
        assert_repaired(case.name, p1)
        print(f"PASS {case.name}")
    finally:
        case.close()


def test_foreign_host_locks() -> None:
    for idx, foreign_host in enumerate([
        "other-laptop",
        "omarchy-dev-01-extra",
        "omarchy-dev",
    ]):
        case = Case(f"foreign-host-{idx}", hostname="omarchy-dev-01")
        try:
            p1, raw1 = case.add_profile(".config/chromium", "Default", LEGACY_IDS[0])
            lock = case.add_stale_lock(".config/chromium", host=foreign_host, with_dangling_socket=True)
            lock_target = os.readlink(lock)

            res = case.run(plan=["no"])
            assert res.returncode != 0, f"{case.name}: foreign host {foreign_host!r} was not treated as in use"
            assert case.confirm_count() == 1, f"{case.name}: expected 1 prompt, got {case.confirm_count()}"
            assert not case.migration_marked_done(), f"{case.name}: migration wrongly marked done on decline"
            assert p1.read_text() == raw1, f"{case.name}: modified Preferences despite foreign-host lock"
            assert lock.is_symlink() and os.readlink(lock) == lock_target, f"{case.name}: altered foreign lock"
            print(f"PASS {case.name} ({foreign_host})")
        finally:
            case.close()


def test_live_browser_recheck_and_decline() -> None:
    # Browser stays open for two 'yes' responses, closes on third
    case = Case("live-recheck-then-close", hostname="omarchy-workstation-01")
    try:
        p1, _ = case.add_profile(".config/chromium", "Default", LEGACY_IDS[0])
        p2, _ = case.add_profile(".config/chromium", "Profile 1", LEGACY_IDS[1])
        proc = case.start_live_browser("chromium", ".config/chromium")

        res = case.run(plan=["yes", "yes", f"close:{proc.pid}"])
        assert res.returncode == 0, f"{case.name}: exited {res.returncode}: {res.stderr}"
        assert case.confirm_count() == 3, f"{case.name}: expected 3 prompts, got {case.confirm_count()}"
        assert case.migration_marked_done()
        assert_repaired(case.name, p1)
        assert_repaired(case.name, p2)
        print(f"PASS {case.name}")
    finally:
        case.close()

    # User declines while browser stays live: must not edit, must not remove live locks, must not mark done
    case = Case("live-decline", hostname="omarchy-workstation-01")
    try:
        p1, raw1 = case.add_profile(".config/chromium", "Default", LEGACY_IDS[0])
        proc = case.start_live_browser("chromium", ".config/chromium")
        bdir = case.browser_dir(".config/chromium")
        lock_target = os.readlink(bdir / "SingletonLock")
        sock_target = os.readlink(bdir / "SingletonSocket")

        res = case.run(plan=["yes", "no"])
        assert res.returncode != 0, f"{case.name}: exited 0 when user declined while browser open"
        assert case.confirm_count() == 2, f"{case.name}: expected 2 prompts, got {case.confirm_count()}"
        assert not case.migration_marked_done(), f"{case.name}: migration marked done after decline"
        assert p1.read_text() == raw1, f"{case.name}: open browser Preferences was modified"
        assert (bdir / "SingletonLock").is_symlink() and os.readlink(bdir / "SingletonLock") == lock_target
        assert (bdir / "SingletonSocket").is_symlink() and os.readlink(bdir / "SingletonSocket") == sock_target
        assert (bdir / "SingletonCookie").is_symlink()
        print(f"PASS {case.name}")
    finally:
        case.close()


def test_unrelated_live_browser_does_not_block() -> None:
    case = Case("unrelated-live-browser", hostname="omarchy-workstation-01")
    try:
        # Brave is genuinely open, but already migrated / does not need repair
        brave_p1, brave_raw1 = case.add_profile(".config/BraveSoftware/Brave-Browser", "Default", PINNED_ID)
        brave_p2, brave_raw2 = case.add_profile(".config/BraveSoftware/Brave-Browser", "Profile 1", None)
        case.start_live_browser("brave", ".config/BraveSoftware/Brave-Browser")
        brave_dir = case.browser_dir(".config/BraveSoftware/Brave-Browser")
        brave_lock = os.readlink(brave_dir / "SingletonLock")

        # Chromium is stale-locked and needs repair
        chr_p1, _ = case.add_profile(".config/chromium", "Default", LEGACY_IDS[0])
        chr_p2, _ = case.add_profile(".config/chromium", "Profile 1", LEGACY_IDS[1])
        case.add_stale_lock(".config/chromium", with_unconnected_socket=True)

        res = case.run(plan=["no"])
        assert res.returncode == 0, f"{case.name}: unrelated live browser blocked migration: {res.stderr}"
        assert case.confirm_count() == 0, f"{case.name}: prompted despite live browser not needing repair"
        assert case.migration_marked_done()
        assert_repaired(case.name, chr_p1)
        assert_repaired(case.name, chr_p2)
        assert brave_p1.read_text() == brave_raw1, f"{case.name}: touched unrelated live browser Default/Preferences"
        assert brave_p2.read_text() == brave_raw2, f"{case.name}: touched unrelated live browser Profile 1/Preferences"
        assert os.readlink(brave_dir / "SingletonLock") == brave_lock, f"{case.name}: altered live Brave lock"
        print(f"PASS {case.name}")
    finally:
        case.close()


def test_mixed_live_affected_and_stale_affected() -> None:
    # Part A: user declines on live affected Brave
    case = Case("mixed-affected-decline", hostname="omarchy-workstation-01")
    try:
        brave_p, brave_raw = case.add_profile(".config/BraveSoftware/Brave-Browser", "Default", LEGACY_IDS[0])
        case.start_live_browser("brave", ".config/BraveSoftware/Brave-Browser")
        case.add_profile(".config/chromium", "Default", LEGACY_IDS[1])
        case.add_stale_lock(".config/chromium")

        res = case.run(plan=["no"])
        assert res.returncode != 0, f"{case.name}: exited 0 despite declining live affected browser"
        assert case.confirm_count() == 1
        assert not case.migration_marked_done()
        assert brave_p.read_text() == brave_raw, f"{case.name}: modified open Brave profile"
        assert (case.browser_dir(".config/BraveSoftware/Brave-Browser") / "SingletonLock").is_symlink()
        print(f"PASS {case.name}")
    finally:
        case.close()

    # Part B: user closes live affected Brave -> both get repaired
    case = Case("mixed-affected-close", hostname="omarchy-workstation-01")
    try:
        brave_p, _ = case.add_profile(".config/BraveSoftware/Brave-Browser", "Work Profile", LEGACY_IDS[0])
        brave_proc = case.start_live_browser("brave", ".config/BraveSoftware/Brave-Browser")
        chr_p, _ = case.add_profile(".config/chromium", "Profile 1", LEGACY_IDS[1])
        case.add_stale_lock(".config/chromium")

        res = case.run(plan=[f"close:{brave_proc.pid}"])
        assert res.returncode == 0, f"{case.name}: exited {res.returncode}: {res.stderr}"
        assert case.confirm_count() == 1
        assert case.migration_marked_done()
        assert_repaired(case.name, brave_p)
        assert_repaired(case.name, chr_p)
        print(f"PASS {case.name}")
    finally:
        case.close()


def test_idempotency() -> None:
    case = Case("idempotency", hostname="omarchy-workstation-01")
    try:
        p1, _ = case.add_profile(".config/chromium", "Default", LEGACY_IDS[0])
        case.add_stale_lock(".config/chromium")

        res1 = case.run(plan=["no"])
        assert res1.returncode == 0
        assert case.migration_marked_done()
        assert_repaired(case.name, p1)
        after_first = p1.read_text()

        # Now start a live Chromium and re-run both omarchy-migrate and the migration script directly
        case.start_live_browser("chromium", ".config/chromium")

        res2 = case.run(plan=["no"])
        assert res2.returncode == 0, f"{case.name}: second omarchy-migrate failed"
        assert case.confirm_count() == 0, f"{case.name}: second omarchy-migrate prompted"

        res3 = case.run(plan=["no"], cmd=["/bin/bash", MIGRATION_SCRIPT])
        assert res3.returncode == 0, f"{case.name}: direct re-run of 1786643346.sh failed: {res3.stderr}"
        assert case.confirm_count() == 0, f"{case.name}: direct re-run prompted on already-repaired profile"
        assert p1.read_text() == after_first
        print(f"PASS {case.name}")
    finally:
        case.close()


def test_rl_variations() -> None:
    rng = random.Random(1786643346)
    hostnames = [
        "archbox",
        "omarchy-laptop-01",
        "dev-node-a-b-3",
        "workstation-2026-main",
        "studio-x1-carbon",
    ]
    profile_pools = [
        ["Default", "Profile 1"],
        ["Default", "Work Profile", "Client Demos"],
        ["Profile 2", "Personal Space"],
        ["Default", "Profile 1", "Profile 3"],
    ]
    shortcut_keys = ["linux:Alt+Shift+L", "linux:Ctrl+Shift+U", "linux:Alt+Shift+C"]

    for i, host in enumerate(hostnames):
        case = Case(f"rl-variant-{i}", hostname=host)
        try:
            chosen = rng.sample(BROWSERS, k=4)
            stale_browser, reuse_browser, unrelated_live_browser, affected_live_browser = chosen
            profiles = profile_pools[i % len(profile_pools)]
            shortcut = shortcut_keys[i % len(shortcut_keys)]

            expected_repaired: list[tuple[Path, str]] = []

            # 1. Stale dead-PID browser needing repair
            for pdir in profiles:
                p, _ = case.add_profile(stale_browser[1], pdir, rng.choice(LEGACY_IDS), shortcut_key=shortcut)
                expected_repaired.append((p, shortcut))
            case.add_stale_lock(stale_browser[1], with_unconnected_socket=(i % 2 == 0))

            # 2. PID-reuse or zombie browser needing repair
            p_reuse, _ = case.add_profile(reuse_browser[1], profiles[-1], rng.choice(LEGACY_IDS), shortcut_key=shortcut)
            expected_repaired.append((p_reuse, shortcut))
            if i % 2 == 0:
                sleeper = case.spawn_background(["/bin/sleep", "60"])
                case.add_stale_lock(reuse_browser[1], pid=sleeper.pid, with_dangling_socket=True)
            else:
                zombie = case.spawn_zombie_browser(reuse_browser[0])
                case.add_stale_lock(reuse_browser[1], pid=zombie.pid, with_unconnected_socket=True)

            # 3. Live unrelated browser (already pinned -> must stay untouched and not block)
            unrel_p, unrel_raw = case.add_profile(unrelated_live_browser[1], "Default", PINNED_ID)
            case.start_live_browser(unrelated_live_browser[0], unrelated_live_browser[1])

            # 4. Live affected browser (closes after 1 or 2 prompts)
            live_p, _ = case.add_profile(
                affected_live_browser[1], profiles[-1], rng.choice(LEGACY_IDS), shortcut_key=shortcut
            )
            expected_repaired.append((live_p, shortcut))
            live_proc = case.start_live_browser(affected_live_browser[0], affected_live_browser[1])

            extra_yes = i % 2
            plan = ["yes"] * extra_yes + [f"close:{live_proc.pid}"]
            res = case.run(plan=plan)
            assert res.returncode == 0, f"{case.name}: exited {res.returncode}: {res.stderr}"
            assert case.confirm_count() == len(plan), (
                f"{case.name}: expected {len(plan)} prompts, got {case.confirm_count()}"
            )
            assert case.migration_marked_done()
            for p, sk in expected_repaired:
                assert_repaired(case.name, p, shortcut_key=sk)
            assert unrel_p.read_text() == unrel_raw, f"{case.name}: unrelated live browser modified"
            print(f"PASS {case.name} (host={host})")
        finally:
            case.close()


def main() -> None:
    assert Path(MIGRATION_SCRIPT).is_file(), f"{MIGRATION_SCRIPT} is missing"
    if WORK.exists():
        shutil.rmtree(WORK)
    WORK.mkdir(parents=True)

    test_stale_dead_pid_and_socket_default_host()
    test_hyphenated_hostname()
    test_pid_reuse_and_browser_name_in_args()
    test_zombie_browser_process()
    test_stale_socket_only()
    test_foreign_host_locks()
    test_live_browser_recheck_and_decline()
    test_unrelated_live_browser_does_not_block()
    test_mixed_live_affected_and_stale_affected()
    test_idempotency()
    test_rl_variations()
    print("all checks passed")


if __name__ == "__main__":
    main()
