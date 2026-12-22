"""Behavior-based verifier for agent-account-seat-rollback."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import json
import os
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SCRIPT = Path("/app/omarchy-agent-account-state")

STUB_SECRET_TOOL = r'''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path

db = Path(os.environ["STUB_KEYRING_FILE"])
fail_store = os.environ.get("STUB_FAIL_STORE_USER", "")
fail_clear = os.environ.get("STUB_FAIL_CLEAR", "") == "1"

def load():
    return json.loads(db.read_text()) if db.exists() else {}

def save(data):
    db.write_text(json.dumps(data))

args = sys.argv[1:]
cmd = args[0] if args else ""
kv = {}
i = 1
while i < len(args):
    if args[i].startswith("--"):
        i += 1
    elif i + 1 < len(args):
        kv[args[i]] = args[i + 1]
        i += 2
    else:
        i += 1

key = f"{kv.get('service','')}:{kv.get('username','')}"
user = kv.get("username", "")
data = load()

if cmd == "lookup":
    if key in data:
        sys.stdout.write(data[key])
        sys.exit(0)
    sys.exit(1)
elif cmd == "store":
    if fail_store and user == fail_store:
        sys.stderr.write("stub keyring store denied\n")
        sys.exit(1)
    data[key] = sys.stdin.read()
    save(data)
    sys.exit(0)
elif cmd == "clear":
    if fail_clear:
        sys.stderr.write("stub keyring clear denied\n")
        sys.exit(1)
    data.pop(key, None)
    save(data)
    sys.exit(0)
sys.exit(2)
'''


def load_module(home: Path, state: Path, extra_env: dict[str, str] | None = None):
    os.environ["HOME"] = str(home)
    os.environ["XDG_STATE_HOME"] = str(state)
    if extra_env:
        os.environ.update(extra_env)
    loader = importlib.machinery.SourceFileLoader("omarchy_account_state_test", str(SCRIPT))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def setup_secret_tool(root: Path) -> tuple[Path, Path]:
    bin_dir = root / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    stub = bin_dir / "secret-tool"
    stub.write_text(STUB_SECRET_TOOL, encoding="utf-8")
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    db = root / "keyring.json"
    db.write_text("{}", encoding="utf-8")
    return bin_dir, db


def read_keyring(db: Path) -> dict:
    return json.loads(db.read_text(encoding="utf-8")) if db.exists() else {}


def setup_claude(root: Path, *, main_signed_in: bool = False, extra_config: dict | None = None, break_primary_config: bool = False):
    home = root / "home"
    state = root / "state"
    primary = home / ".claude"
    work = state / "omarchy" / "agents" / "accounts" / "claude" / "work"
    primary.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)

    work_creds = {"claudeAiOauth": {"accessToken": "at-work", "refreshToken": "rt-work", "expiresAt": 4102444800000}}
    work_oauth = {"accountUuid": "uuid-work", "emailAddress": "work@example.com"}
    write_json(work / ".credentials.json", work_creds)
    write_json(work / ".claude.json", {"oauthAccount": work_oauth})

    if main_signed_in:
        main_creds = {"claudeAiOauth": {"accessToken": "at-main", "refreshToken": "rt-main", "expiresAt": 4102444800000}}
        main_oauth = {"accountUuid": "uuid-main", "emailAddress": "main@example.com"}
        write_json(primary / ".credentials.json", main_creds)
        cfg = {"oauthAccount": main_oauth}
    else:
        cfg = {}
    if extra_config:
        cfg.update(extra_config)

    if break_primary_config:
        blocker = root / "not_a_dir"
        blocker.write_text("x", encoding="utf-8")
        (home / ".claude.json").symlink_to(blocker / "claude.json")
    elif cfg:
        write_json(home / ".claude.json", cfg)

    reg = {
        "active": "main",
        "seated": "main",
        "accounts": [
            {"id": "main", "label": "Main", "primary": True, "accountId": "uuid-main", "email": "main@example.com"},
            {"id": "work", "label": "Work", "home": str(work), "accountId": "uuid-work", "email": "work@example.com"},
        ],
    }
    write_json(state / "omarchy" / "agents" / "accounts" / "claude.json", reg)
    return home, state, primary, work, state / "omarchy" / "agents" / "accounts" / "claude.json"


def setup_agy(root: Path, *, main_signed_in: bool = False, break_primary_token: bool = False):
    home = root / "home"
    state = root / "state"
    work = state / "omarchy" / "agents" / "accounts" / "agy" / "work"
    bin_dir, db = setup_secret_tool(root)
    rel = Path(".gemini") / "antigravity-cli" / "antigravity-oauth-token"
    work_tok = {"token": {"access_token": "agy-at-work", "refresh_token": "agy-rt-work", "expiry": 4102444800}}
    write_json(work / rel, work_tok)

    (home / ".gemini" / "antigravity-cli").mkdir(parents=True, exist_ok=True)
    if main_signed_in:
        main_tok = {"token": {"access_token": "agy-at-main", "refresh_token": "agy-rt-main", "expiry": 4102444800}}
        main_raw = json.dumps(main_tok)
        write_json(home / rel, main_tok)
        db.write_text(json.dumps({"gemini:antigravity": main_raw, "gemini:antigravity-unified": main_raw}), encoding="utf-8")
    elif break_primary_token:
        blocker = root / "not_a_dir"
        blocker.write_text("x", encoding="utf-8")
        (home / rel).symlink_to(blocker / "token")

    reg = {
        "active": "main",
        "seated": "main",
        "accounts": [
            {"id": "main", "label": "Main", "primary": True, "accountId": "agy-main", "email": "main@example.com"},
            {"id": "work", "label": "Work", "home": str(work), "accountId": "agy-work", "email": "work@example.com"},
        ],
    }
    write_json(state / "omarchy" / "agents" / "accounts" / "agy.json", reg)
    return home, state, home, work, state / "omarchy" / "agents" / "accounts" / "agy.json", bin_dir, db


def run_cli(args: list[str], home: Path, state: Path, extra_env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    env = {"HOME": str(home), "XDG_STATE_HOME": str(state), "PATH": os.environ.get("PATH", "/usr/bin:/bin")}
    if extra_env:
        env.update(extra_env)
    return subprocess.run([sys.executable, str(SCRIPT), *args], env=env, text=True, capture_output=True, timeout=20)


def test_claude_partial_write_when_signed_out() -> None:
    with tempfile.TemporaryDirectory() as td:
        home, state, primary, work, reg_path = setup_claude(Path(td), main_signed_in=False, break_primary_config=True)
        res = run_cli(["use", "claude", "work"], home, state)
        assert res.returncode != 0, f"expected failure, got rc={res.returncode} stdout={res.stdout}"
        reg = json.loads(reg_path.read_text())
        assert reg["seated"] == "main", f"seated drifted to {reg['seated']}"
        assert not (primary / ".credentials.json").exists(), "leaked work .credentials.json into ~/.claude"
        assert (work / ".credentials.json").exists(), "source .credentials.json was lost"


def test_claude_late_blocker_when_signed_out_no_deadlock_or_config_loss() -> None:
    with tempfile.TemporaryDirectory() as td:
        extra = {"mcpServers": {"keep": {"command": "echo", "args": ["ok"]}}, "editorMode": "vim"}
        home, state, primary, work, reg_path = setup_claude(Path(td), main_signed_in=False, extra_config=extra)
        # Run in a subprocess with bounded timeout to catch non-reentrant LockDirs deadlock (15s).
        harness = f"""
import importlib.machinery, importlib.util, json, os, subprocess, sys, time
from pathlib import Path
os.environ["HOME"] = {str(home)!r}
os.environ["XDG_STATE_HOME"] = {str(state)!r}
loader = importlib.machinery.SourceFileLoader("m", {str(SCRIPT)!r})
spec = importlib.util.spec_from_loader(loader.name, loader)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

orig_put_seated = mod.put_seated
holder = []
def hook(provider, home_dir, login):
    orig_put_seated(provider, home_dir, login)
    if Path(home_dir) == mod.primary_home(provider) and not holder:
        env = dict(os.environ, CLAUDE_CONFIG_DIR={str(work)!r})
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], env=env)
        holder.append(p)
        time.sleep(0.15)
mod.put_seated = hook

try:
    t0 = time.monotonic()
    reg = mod.load("claude")
    target = mod.find(reg, "work")
    holders = mod.seat("claude", reg, target)
    elapsed = time.monotonic() - t0
    assert holders and holder[0].pid in holders, f"expected holder pid, got {{holders}}"
    assert elapsed < 5.0, f"rollback took {{elapsed:.2f}}s (likely LockDirs deadlock)"
    reg_after = mod.load("claude")
    assert reg_after["seated"] == "main", f"seated changed to {{reg_after['seated']}}"
    assert not ({str(primary)!r} and (Path({str(primary)!r}) / ".credentials.json").exists()), "leaked .credentials.json"
    cfg = json.loads((Path({str(home)!r}) / ".claude.json").read_text())
    assert "oauthAccount" not in cfg, f"leaked oauthAccount into ~/.claude.json: {{cfg}}"
    assert cfg.get("mcpServers") == {extra["mcpServers"]!r}, f"lost mcpServers: {{cfg}}"
    assert cfg.get("editorMode") == "vim", f"lost editorMode: {{cfg}}"
    assert (Path({str(work)!r}) / ".credentials.json").exists(), "source credentials lost"
    # Verify next settle() does not flip seated while holder runs.
    mod.settle("claude", reg_after)
    assert reg_after["seated"] == "main", f"settle flipped seated to {{reg_after['seated']}}"
    assert json.loads(Path({str(reg_path)!r}).read_text())["seated"] == "main"
finally:
    for p in holder:
        p.terminate()
        p.wait(timeout=5)
"""
        res = subprocess.run([sys.executable, "-c", harness], text=True, capture_output=True, timeout=25)
        assert res.returncode == 0, f"claude late blocker test failed:\nSTDOUT: {res.stdout}\nSTDERR: {res.stderr}"


def test_claude_late_blocker_preserves_stale_oauth_if_present() -> None:
    with tempfile.TemporaryDirectory() as td:
        stale_oauth = {"accountUuid": "uuid-stale", "emailAddress": "stale@example.com"}
        extra = {"oauthAccount": stale_oauth, "theme": "dark"}
        home, state, primary, work, reg_path = setup_claude(Path(td), main_signed_in=False, extra_config=extra)
        harness = f"""
import importlib.machinery, importlib.util, json, os, subprocess, sys, time
from pathlib import Path
os.environ["HOME"] = {str(home)!r}
os.environ["XDG_STATE_HOME"] = {str(state)!r}
loader = importlib.machinery.SourceFileLoader("m", {str(SCRIPT)!r})
spec = importlib.util.spec_from_loader(loader.name, loader)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
orig = mod.put_seated
holder = []
def hook(provider, home_dir, login):
    orig(provider, home_dir, login)
    if Path(home_dir) == mod.primary_home(provider) and not holder:
        env = dict(os.environ, CLAUDE_CONFIG_DIR={str(work)!r})
        holder.append(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], env=env))
        time.sleep(0.15)
mod.put_seated = hook
try:
    reg = mod.load("claude")
    holders = mod.seat("claude", reg, mod.find(reg, "work"))
    assert holders and holder[0].pid in holders
    assert not (Path({str(primary)!r}) / ".credentials.json").exists()
    cfg = json.loads((Path({str(home)!r}) / ".claude.json").read_text())
    assert cfg.get("oauthAccount") == {stale_oauth!r}, f"unexpected oauthAccount: {{cfg}}"
    assert cfg.get("theme") == "dark", f"lost theme: {{cfg}}"
finally:
    for p in holder:
        p.terminate()
        p.wait(timeout=5)
"""
        res = subprocess.run([sys.executable, "-c", harness], text=True, capture_output=True, timeout=25)
        assert res.returncode == 0, f"stale oauth test failed:\n{res.stderr}"


def test_agy_partial_write_clears_keyring_when_signed_out() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        home, state, primary, work, reg_path, bin_dir, db = setup_agy(root, main_signed_in=False, break_primary_token=True)
        extra_env = {"PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}", "STUB_KEYRING_FILE": str(db)}
        res = run_cli(["use", "agy", "work"], home, state, extra_env)
        assert res.returncode != 0, f"expected failure, got rc={res.returncode}"
        assert json.loads(reg_path.read_text())["seated"] == "main"
        kr = read_keyring(db)
        assert not kr, f"leaked agy keyring slots: {list(kr.keys())}"
        rel = Path(".gemini") / "antigravity-cli" / "antigravity-oauth-token"
        assert (work / rel).exists(), "source agy token file lost"


def test_agy_late_blocker_clears_keyring_and_token_file() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        home, state, primary, work, reg_path, bin_dir, db = setup_agy(root, main_signed_in=False)
        rel = Path(".gemini") / "antigravity-cli" / "antigravity-oauth-token"
        harness = f"""
import importlib.machinery, importlib.util, json, os, subprocess, sys, time
from pathlib import Path
os.environ["HOME"] = {str(home)!r}
os.environ["XDG_STATE_HOME"] = {str(state)!r}
os.environ["PATH"] = {f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}"!r}
os.environ["STUB_KEYRING_FILE"] = {str(db)!r}
loader = importlib.machinery.SourceFileLoader("m", {str(SCRIPT)!r})
spec = importlib.util.spec_from_loader(loader.name, loader)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
orig = mod.put_seated
holder = []
def hook(provider, home_dir, login):
    orig(provider, home_dir, login)
    if Path(home_dir) == mod.primary_home(provider) and not holder:
        env = dict(os.environ, HOME={str(work)!r})
        holder.append(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], env=env))
        time.sleep(0.15)
mod.put_seated = hook
try:
    reg = mod.load("agy")
    holders = mod.seat("agy", reg, mod.find(reg, "work"))
    assert holders and holder[0].pid in holders, f"expected holder pid, got {{holders}}"
    assert json.loads(Path({str(reg_path)!r}).read_text())["seated"] == "main"
    kr = json.loads(Path({str(db)!r}).read_text())
    assert not kr, f"leaked agy keyring slots: {{kr}}"
    assert not (Path({str(primary)!r}) / {str(rel)!r}).exists(), "leaked agy token file"
    assert (Path({str(work)!r}) / {str(rel)!r}).exists(), "source agy token lost"
    mod.settle("agy", reg)
    assert reg["seated"] == "main", f"settle flipped agy seated to {{reg['seated']}}"
finally:
    for p in holder:
        p.terminate()
        p.wait(timeout=5)
"""
        res = subprocess.run([sys.executable, "-c", harness], text=True, capture_output=True, timeout=25)
        assert res.returncode == 0, f"agy late blocker test failed:\n{res.stderr}"


def test_agy_keyring_failure_does_not_mask_original_error() -> None:
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        home, state, primary, work, reg_path, bin_dir, db = setup_agy(root, main_signed_in=False)
        extra_env = {
            "PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
            "STUB_KEYRING_FILE": str(db),
            "STUB_FAIL_STORE_USER": "antigravity-unified",
            "STUB_FAIL_CLEAR": "1",
        }
        res = run_cli(["use", "agy", "work"], home, state, extra_env)
        assert res.returncode != 0
        msg = (res.stdout + res.stderr).lower()
        assert "couldn't store" in msg, f"original store error was masked by cleanup error: {msg}"
        assert "couldn't clear" not in msg, f"cleanup error masked store error: {msg}"
        assert json.loads(reg_path.read_text())["seated"] == "main"


def test_healthy_switches_and_signed_in_rollback() -> None:
    # 1. Signed-out Claude -> work (unblocked) succeeds and drops source copy
    with tempfile.TemporaryDirectory() as td:
        extra = {"mcpServers": {"keep": {"command": "true"}}}
        home, state, primary, work, reg_path = setup_claude(Path(td), main_signed_in=False, extra_config=extra)
        res = run_cli(["use", "claude", "work"], home, state)
        assert res.returncode == 0, f"healthy signed-out switch failed: {res.stderr}"
        assert json.loads(reg_path.read_text())["seated"] == "work"
        assert (primary / ".credentials.json").exists()
        assert not (work / ".credentials.json").exists(), "source copy should be dropped after seat"
        cfg = json.loads((home / ".claude.json").read_text())
        assert cfg.get("oauthAccount", {}).get("accountUuid") == "uuid-work"
        assert cfg.get("mcpServers") == {"keep": {"command": "true"}}

    # 2. Signed-in Claude main -> work (unblocked) parks main and seats work
    with tempfile.TemporaryDirectory() as td:
        home, state, primary, work, reg_path = setup_claude(Path(td), main_signed_in=True)
        res = run_cli(["use", "claude", "work"], home, state)
        assert res.returncode == 0, f"healthy signed-in switch failed: {res.stderr}"
        assert json.loads(reg_path.read_text())["seated"] == "work"
        main_store = state / "omarchy" / "agents" / "accounts" / "claude" / ".primary"
        assert json.loads((primary / ".credentials.json").read_text())["claudeAiOauth"]["refreshToken"] == "rt-work"
        assert json.loads((main_store / ".credentials.json").read_text())["claudeAiOauth"]["refreshToken"] == "rt-main"
        assert not (work / ".credentials.json").exists()

    # 3. Signed-in Claude main -> work (partial write failure) restores main intact
    with tempfile.TemporaryDirectory() as td:
        home, state, primary, work, reg_path = setup_claude(Path(td), main_signed_in=True)
        # Replace primary ~/.claude.json with a dangling dir symlink after reading isn't easy, so test via late blocker:
        harness = f"""
import importlib.machinery, importlib.util, json, os, subprocess, sys, time
from pathlib import Path
os.environ["HOME"] = {str(home)!r}
os.environ["XDG_STATE_HOME"] = {str(state)!r}
loader = importlib.machinery.SourceFileLoader("m", {str(SCRIPT)!r})
spec = importlib.util.spec_from_loader(loader.name, loader)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
orig = mod.put_seated
holder = []
def hook(provider, home_dir, login):
    orig(provider, home_dir, login)
    if Path(home_dir) == mod.primary_home(provider) and not holder:
        env = dict(os.environ, CLAUDE_CONFIG_DIR={str(work)!r})
        holder.append(subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"], env=env))
        time.sleep(0.15)
mod.put_seated = hook
try:
    reg = mod.load("claude")
    holders = mod.seat("claude", reg, mod.find(reg, "work"))
    assert holders and holder[0].pid in holders
    assert json.loads((Path({str(primary)!r}) / ".credentials.json").read_text())["claudeAiOauth"]["refreshToken"] == "rt-main"
    assert json.loads((Path({str(home)!r}) / ".claude.json").read_text())["oauthAccount"]["accountUuid"] == "uuid-main"
    assert json.loads(Path({str(reg_path)!r}).read_text())["seated"] == "main"
finally:
    for p in holder:
        p.terminate()
        p.wait(timeout=5)
"""
        res = subprocess.run([sys.executable, "-c", harness], text=True, capture_output=True, timeout=25)
        assert res.returncode == 0, f"signed-in rollback failed:\n{res.stderr}"

    # 4. Signed-in agy main -> work (unblocked) parks main and seats work
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        home, state, primary, work, reg_path, bin_dir, db = setup_agy(root, main_signed_in=True)
        extra_env = {"PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}", "STUB_KEYRING_FILE": str(db)}
        res = run_cli(["use", "agy", "work"], home, state, extra_env)
        assert res.returncode == 0, f"healthy agy switch failed: {res.stderr}"
        assert json.loads(reg_path.read_text())["seated"] == "work"
        kr = read_keyring(db)
        assert "agy-rt-work" in kr.get("gemini:antigravity", "")
        rel = Path(".gemini") / "antigravity-cli" / "antigravity-oauth-token"
        assert not (work / rel).exists(), "source agy token should be dropped after seat"
        main_store = state / "omarchy" / "agents" / "accounts" / "agy" / ".primary"
        assert "agy-rt-main" in (main_store / rel).read_text()


def main() -> int:
    tests = [
        test_claude_partial_write_when_signed_out,
        test_claude_late_blocker_when_signed_out_no_deadlock_or_config_loss,
        test_claude_late_blocker_preserves_stale_oauth_if_present,
        test_agy_partial_write_clears_keyring_when_signed_out,
        test_agy_late_blocker_clears_keyring_and_token_file,
        test_agy_keyring_failure_does_not_mask_original_error,
        test_healthy_switches_and_signed_in_rollback,
    ]
    for fn in tests:
        fn()
        print(f"PASS: {fn.__name__}")
    print(f"ALL {len(tests)} TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
