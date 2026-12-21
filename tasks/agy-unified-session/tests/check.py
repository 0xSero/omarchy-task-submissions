"""Separate, offline verifier for the account and usage commands."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ACCOUNT_ADD = Path("/app/bin/omarchy-agent-account-add")
USAGE_AGY = Path("/app/bin/omarchy-agent-usage-agy")
DEFAULT_PATH = os.environ.get("PATH") or "/usr/local/bin:/usr/bin:/bin"
SHEBANG = f"#!{sys.executable}\n"

# Keep the response fixtures out of the environment inherited by the two programs.
STUB = SHEBANG + r'''
import json
import sys
from pathlib import Path

root = Path(__file__).parent
config = json.loads((root / "config.json").read_text())
args = sys.argv[1:]
with (root / "calls.jsonl").open("a") as log:
    print(json.dumps([Path(sys.argv[0]).name, *args]), file=log)
'''

FAKE_SECRET_TOOL = STUB + '''
if args[:1] != ["lookup"]:
    sys.exit(2)
kv = dict(zip(args[1::2], args[2::2]))
if kv.get("service") != "gemini":
    sys.exit(1)
value, rc = {
    "antigravity-unified": (config.get("unified_keyring"), config.get("unified_keyring_rc", 0)),
    "antigravity": (config.get("legacy_keyring"), config.get("legacy_keyring_rc", 0)),
}.get(kv.get("username"), (None, 1))
if not value:
    sys.exit(1)
print(value)
sys.exit(rc)
'''

FAKE_AGY = STUB + '''
import argparse

if args in (["--help"], ["-h"], ["login", "--help"], ["login", "-h"]):
    print("agy 1.6.0 (unified Google session)")
    print("  agy login                 Sign in via local OAuth callback")
    print("  agy login --status        Show unified session status")
    print("  agy -p /usage --output-format json")
    sys.exit(0)

if args == ["--version"]:
    print("agy 1.6.0")
    sys.exit(0)

if args == ["acp", "--login"]:
    print("unified Google session is active; run 'agy login' to sign in again", file=sys.stderr)
    sys.exit(1)

if args == ["login"]:
    if config.get("login_fail"):
        print("OAuth callback cancelled", file=sys.stderr)
        sys.exit(1)
    path = Path.home() / ".gemini" / "antigravity-cli" / "antigravity-oauth-token-unified"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "id_token_email": config.get("login_email", "new@example.test"),
        "user_tier": config.get("login_tier", "Ultra"),
        "access_token": "SECRET_ACCESS_NEW",
        "refresh_token": "SECRET_REFRESH_NEW",
    }))
    path.chmod(0o600)
    print("Signed in via unified Google session.")
    sys.exit(0)

if args == ["login", "--status"]:
    if "status_stderr" in config:
        print(config["status_stderr"], file=sys.stderr)
    if "status_stdout" in config:
        print(config["status_stdout"])
        sys.exit(config.get("status_rc", 0))
    print("Not signed in", file=sys.stderr)
    sys.exit(1)

parser = argparse.ArgumentParser(allow_abbrev=False)
parser.add_argument("-p", choices=["/usage"], required=True)
parser.add_argument("--output-format", choices=["json"], required=True)
parser.parse_args(args)
(root / "usage-called").touch()
if config.get("usage_fail"):
    print(json.dumps({"error": "upstream diagnostic SECRET_ACCESS_STDOUT"}))
    print("callback diagnostic SECRET_REFRESH_STDERR", file=sys.stderr)
    sys.exit(1)
if config.get("usage_bad_utf8"):
    sys.stdout.buffer.write(bytes.fromhex("fffe0a"))
    sys.exit(0)
print(config["usage"])
sys.exit(config.get("usage_rc", 0))
'''

FAKE_PROVIDER = STUB + '''
sys.exit(1 if config.get("provider_fail") else 0)
'''


def filtered_path(tmp, missing):
    """Hide the installed copy too, while retaining interpreters and utilities."""
    if not missing:
        return DEFAULT_PATH
    paths = []
    for index, directory in enumerate(dict.fromkeys(DEFAULT_PATH.split(os.pathsep))):
        source = Path(directory)
        if not (source / missing).exists():
            paths.append(directory)
            continue
        target = tmp / f"without-{missing}-{index}"
        if not target.exists():
            target.mkdir()
            for item in source.iterdir():
                if item.name != missing:
                    (target / item.name).symlink_to(item.absolute())
        paths.append(str(target))
    return os.pathsep.join(paths)


def make_env(tmp, *, unified_file=None, legacy_file=None, dir_stores=(), missing=None, **config):
    case = Path(tempfile.mkdtemp(dir=tmp))
    home = case / "home"
    home.mkdir()
    for suffix, raw in (("-unified", unified_file), ("", legacy_file)):
        path = home / ".gemini" / "antigravity-cli" / ("antigravity-oauth-token" + suffix)
        if suffix in dir_stores:
            path.mkdir(parents=True, exist_ok=True)
        elif isinstance(raw, bytes):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        elif raw is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(raw)

    stubs = case / "bin"
    stubs.mkdir()
    (stubs / "config.json").write_text(json.dumps(config))
    commands = {"agy": FAKE_AGY, "secret-tool": FAKE_SECRET_TOOL}
    for name in ("muse", "opencode", "copilot", "cursor-agent"):
        commands[name] = FAKE_PROVIDER
    for name, text in commands.items():
        if name != missing:
            path = stubs / name
            path.write_text(text)
            path.chmod(0o755)
    return {"HOME": str(home), "PATH": f"{stubs}:{filtered_path(tmp, missing)}"}, stubs


def read_calls(stubs):
    log = stubs / "calls.jsonl"
    if not log.exists():
        return []
    probes = {
        ("agy", "--help"), ("agy", "-h"), ("agy", "--version"),
        ("agy", "login", "--help"), ("agy", "login", "-h"),
    }
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    return [call for call in calls if tuple(call) not in probes]


def assert_no_secrets(raw):
    for marker in ("SECRET_ACCESS_", "SECRET_REFRESH_"):
        assert marker not in raw, "A credential was printed"


def run_add(env, *args):
    proc = subprocess.run([str(ACCOUNT_ADD), *args], env=env, text=True, capture_output=True, timeout=10)
    assert_no_secrets(proc.stdout + proc.stderr)
    if "--events" not in args:
        assert "@@omarchy" not in proc.stdout + proc.stderr, args
    return proc


def assert_login(stubs):
    calls = read_calls(stubs)
    assert ["agy", "login"] in calls, calls
    assert ["agy", "acp", "--login"] not in calls, calls


def test_account_add(tmp):
    for alias in ("agy", "gemini"):
        for flags in ([], ["--events"]):
            for fail in (False, True):
                env, stubs = make_env(tmp, login_fail=fail)
                proc = run_add(env, *flags, alias)
                assert_login(stubs)
                assert (proc.returncode != 0) == fail, (alias, flags, fail, proc)
                if flags:
                    event = "@@omarchy fail" if fail else "@@omarchy status"
                    assert event in proc.stdout, (alias, event, proc.stdout)
                    if not fail:
                        assert "@@omarchy fail" not in proc.stdout, (alias, proc.stdout)

    env, stubs = make_env(tmp, missing="agy")
    proc = run_add(env, "--events", "agy")
    assert proc.returncode > 0 and "@@omarchy fail" in proc.stdout, proc
    assert not read_calls(stubs), read_calls(stubs)

    for arg, expected in (
        ("muse", ["muse", "login"]),
        ("opencode", ["opencode", "auth", "login", "opencode", "--method", "device"]),
        ("copilot", ["copilot", "login"]),
        ("cursor", ["cursor-agent", "login"]),
        ("cursor-agent", ["cursor-agent", "login"]),
    ):
        env, stubs = make_env(tmp)
        proc = run_add(env, arg)
        assert proc.returncode == 0, (arg, proc)
        assert read_calls(stubs) == [expected], (arg, read_calls(stubs))

    env, stubs = make_env(tmp, provider_fail=True)
    proc = run_add(env, "--events", "muse")
    assert proc.returncode > 0 and "@@omarchy fail" in proc.stdout, proc
    assert read_calls(stubs) == [["muse", "login"]], read_calls(stubs)

    env, stubs = make_env(tmp)
    assert run_add(env, "unknown-provider").returncode != 0
    assert not read_calls(stubs), read_calls(stubs)


def run_usage(env, stubs, status, *, account=None, available=True):
    (stubs / "usage-called").unlink(missing_ok=True)
    proc = subprocess.run([str(USAGE_AGY)], env=env, text=True, capture_output=True, timeout=10)
    assert_no_secrets(proc.stdout + proc.stderr)
    assert proc.returncode == 0, proc
    out = json.loads(proc.stdout)
    assert_no_secrets(json.dumps(out))
    assert isinstance(out, dict) and out["agent"] == "Gemini", out
    assert out["status"] == status, (status, out)
    if status == "auth_required":
        assert out["message"] == "Waiting for auth", out
        calls = read_calls(stubs)
        assert not any("/usage" in arg for call in calls for arg in call), calls
    else:
        assert out["account"] == account, (account, out)
        if available:
            assert (stubs / "usage-called").exists(), read_calls(stubs)
    if status == "error":
        assert isinstance(out["message"], str) and out["message"].strip(), out
        assert "limits" not in out, out
        for raw_marker in ("upstream diagnostic", "callback diagnostic", "not-json"):
            assert raw_marker not in proc.stdout + proc.stderr, (raw_marker, out)
    return out


def token(email, tier):
    return json.dumps({
        "id_token_email": email,
        "user_tier": tier,
        "access_token": "SECRET_ACCESS_STORE",
        "refresh_token": "SECRET_REFRESH_STORE",
    })


UNIFIED_KEY = token("key@example.test", "Ultra")
UNIFIED_FILE = token("file@example.test", "Pro")
LEGACY_KEY = token("old-key@example.test", "LegacyTier")
LEGACY_FILE = token("old-file@example.test", "Starter")
SIGNED_IN = "Signed in as cli@example.test"


def check_ok(tmp, account, tier, *, response=None, **stores):
    usage = {"limits": [{"window": "5h", "used_percent": 12}], **(response or {})}
    env, stubs = make_env(tmp, usage=json.dumps(usage), **stores)
    out = run_usage(env, stubs, "ok", account=account)
    assert out["tier"] == tier, (tier, out)
    assert out["limits"] == usage["limits"], out


def test_composition(tmp):
    limits = [{"window": "weekly", "used_percent": 61}]
    env, stubs = make_env(
        tmp, legacy_keyring=LEGACY_KEY, legacy_file=LEGACY_FILE,
        login_email="just-added@example.test", login_tier="Plus",
        usage=json.dumps({"limits": limits}),
    )
    assert run_add(env, "agy").returncode == 0
    assert_login(stubs)
    out = run_usage(env, stubs, "ok", account="just-added@example.test")
    assert out["tier"] == "Plus" and out["limits"] == limits, out


def test_sessions(tmp):
    check_ok(tmp, "key@example.test", "Ultra", unified_keyring=UNIFIED_KEY)
    check_ok(tmp, "file@example.test", "Pro", unified_file=UNIFIED_FILE)
    check_ok(tmp, "cli@example.test", "Free", status_stdout=SIGNED_IN, response={"tier": "Free"})
    check_ok(tmp, "old-key@example.test", "LegacyTier", legacy_keyring=LEGACY_KEY)
    check_ok(tmp, "old-file@example.test", "Starter", legacy_file=LEGACY_FILE)

    # Exercise each boundary with conflicting identities and no usage metadata.
    legacy = {"legacy_keyring": LEGACY_KEY, "legacy_file": LEGACY_FILE}
    check_ok(tmp, "old-key@example.test", "LegacyTier", **legacy)
    check_ok(tmp, "cli@example.test", "", status_stdout=SIGNED_IN, **legacy)
    check_ok(tmp, "file@example.test", "Pro", unified_file=UNIFIED_FILE, status_stdout=SIGNED_IN, **legacy)
    check_ok(tmp, "key@example.test", "Ultra", unified_keyring=UNIFIED_KEY,
             unified_file=UNIFIED_FILE, status_stdout=SIGNED_IN, **legacy)

    check_ok(tmp, "reported@example.test", "Business", unified_keyring=UNIFIED_KEY, response={
        "account": "reported@example.test", "tier": "Business",
        "limits": [{"window": "weekly", "used_percent": 42}, {"window": "5h", "used_percent": 8}],
        "token": "SECRET_ACCESS_USAGE_TOKEN",
        "access_token": "SECRET_ACCESS_USAGE", "refresh_token": "SECRET_REFRESH_USAGE",
    })
    check_ok(tmp, "reported@example.test", "Pro", unified_file=UNIFIED_FILE,
             response={"account": "reported@example.test", "limits": []})
    check_ok(tmp, "file@example.test", "Pro", unified_file=UNIFIED_FILE,
             response={"account": "", "tier": ""})

    for bad in ("{broken", "{}", '{"expires_in": 60}', '[]', '{"token":"  "}'):
        check_ok(tmp, "old-file@example.test", "Starter", unified_file=bad, legacy_file=LEGACY_FILE)
        check_ok(tmp, "cli@example.test", "", unified_file=bad, status_stdout=SIGNED_IN)
        check_ok(tmp, "file@example.test", "Pro", unified_keyring=bad, unified_file=UNIFIED_FILE)
        check_ok(tmp, "old-file@example.test", "Starter", legacy_keyring=bad, legacy_file=LEGACY_FILE)
    for key, value in (("token", "SECRET_ACCESS_ONLY"), ("access_token", "SECRET_ACCESS_ONLY"),
                       ("refresh_token", "SECRET_REFRESH_ONLY"), ("user_tier", "Team"),
                       ("id_token_email", "only@example.test")):
        check_ok(tmp, value if key == "id_token_email" else "", value if key == "user_tier" else "",
                 unified_file=json.dumps({key: value}), **legacy)

    check_ok(tmp, "file@example.test", "Pro", unified_file=UNIFIED_FILE, missing="secret-tool")
    check_ok(tmp, "cli@example.test", "", status_stdout=SIGNED_IN, missing="secret-tool")
    check_ok(tmp, "old-key@example.test", "LegacyTier", status_stdout=SIGNED_IN, status_rc=1, **legacy)
    check_ok(tmp, "file@example.test", "Pro", unified_keyring=UNIFIED_KEY, unified_keyring_rc=1,
             unified_file=UNIFIED_FILE)
    check_ok(tmp, "old-file@example.test", "Starter", legacy_keyring=LEGACY_KEY, legacy_keyring_rc=1,
             legacy_file=LEGACY_FILE)
    check_ok(tmp, "old-file@example.test", "Starter", dir_stores=("-unified",), legacy_file=LEGACY_FILE)
    check_ok(tmp, "old-file@example.test", "Starter", unified_file=b"\xff\xfe", legacy_file=LEGACY_FILE)
    check_ok(tmp, "cli@example.test", "", unified_file=b"\xff\xfe", status_stdout=SIGNED_IN)


def test_signed_out(tmp):
    for stores in (
        {}, {"status_stdout": ""}, {"status_stdout": "ok"},
        {"status_stdout": "", "status_stderr": SIGNED_IN},
        {"status_stdout": "Signed in as invalid"},
        {"status_stdout": "Signed in as stale@example.test", "status_rc": 1},
        {"unified_keyring": "{}", "legacy_file": "{broken"},
        {"unified_keyring": UNIFIED_KEY, "unified_keyring_rc": 1},
        {"dir_stores": ("-unified",), "legacy_file": b"\xff\xfe"},
        {"missing": "agy"},
    ):
        env, stubs = make_env(tmp, usage='{"limits":[]}', **stores)
        run_usage(env, stubs, "auth_required")


def test_usage_errors(tmp):
    for options in (
        {"usage_fail": True},
        {"usage": '{"limits":[]}', "usage_rc": 1},
        {"usage": "not-json SECRET_ACCESS_BAD_JSON"},
        {"usage_bad_utf8": True},
        {"usage": "[]"},
        {"usage": "null"},
        {"missing": "agy"},
    ):
        env, stubs = make_env(tmp, unified_keyring=UNIFIED_KEY, **options)
        run_usage(env, stubs, "error", account="key@example.test", available="missing" not in options)

    env, stubs = make_env(tmp, status_stdout=SIGNED_IN, legacy_file=LEGACY_FILE, usage_fail=True)
    run_usage(env, stubs, "error", account="cli@example.test")


def main():
    with tempfile.TemporaryDirectory() as raw_tmp:
        tmp = Path(raw_tmp)
        test_account_add(tmp)
        test_composition(tmp)
        test_sessions(tmp)
        test_signed_out(tmp)
        test_usage_errors(tmp)


if __name__ == "__main__":
    main()
