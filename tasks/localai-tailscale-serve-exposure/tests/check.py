import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

APP = Path("/app")
CLI = APP / "cli.py"
DEFAULT_CONFIG = APP / "profiles.json"

FAKE_TAILSCALE = """#!/usr/bin/env python3
import json
import os
import sys

args = sys.argv[1:]
with open(os.environ["FAKE_TS_LOG"], "a", encoding="utf-8") as handle:
    handle.write(json.dumps(args) + "\\n")

state_path = os.environ["FAKE_TS_STATE"]


def load():
    try:
        with open(state_path, encoding="utf-8") as handle:
            return json.load(handle)
    except Exception:
        return {}


def save(data):
    with open(state_path, "w", encoding="utf-8") as handle:
        json.dump(data, handle)


if args and args[0] == "serve":
    rest = args[1:]
    if len(rest) == 3 and rest[0] == "--bg":
        if not rest[1].startswith("--http=") or not rest[2].startswith("http://"):
            print("invalid serve invocation", file=sys.stderr)
            sys.exit(2)
        port = rest[1].split("=", 1)[1]
        if rest[2] != "http://127.0.0.1:" + port:
            print("unsupported target", file=sys.stderr)
            sys.exit(2)
        failure = os.environ.get("FAKE_TS_FAIL_SERVE")
        if failure:
            print(failure if failure != "1" else "serve failed", file=sys.stderr)
            sys.exit(1)
        mapping = load()
        mapping[port] = rest[2]
        save(mapping)
        print("ok")
        sys.exit(0)
    if len(rest) == 2 and rest[0].startswith("--http=") and rest[1] == "off":
        port = rest[0].split("=", 1)[1]
        failure = os.environ.get("FAKE_TS_FAIL_OFF")
        if failure:
            print(failure if failure != "1" else "serve off failed", file=sys.stderr)
            sys.exit(1)
        mapping = load()
        if port in mapping:
            del mapping[port]
            save(mapping)
            print("ok")
            sys.exit(0)
        print("handler does not exist", file=sys.stderr)
        sys.exit(1)
    print("invalid serve arguments", file=sys.stderr)
    sys.exit(2)

if args and args[0] == "status":
    if os.environ.get("FAKE_TS_FAIL_STATUS"):
        print("status failed", file=sys.stderr)
        sys.exit(1)
    dns = os.environ.get("FAKE_TS_DNS", "modelbox.tail1234.ts.net.")
    print(json.dumps({"Self": {"DNSName": dns}}))
    sys.exit(0)

print("unsupported tailscale command", file=sys.stderr)
sys.exit(2)
"""


class Ctx:
    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="localai-ts-"))
        self.home = self.root / "home"
        self.home.mkdir()
        self.bin = self.root / "bin"
        self.bin.mkdir()
        script = self.bin / "tailscale"
        script.write_text(FAKE_TAILSCALE, encoding="utf-8")
        script.chmod(0o755)
        self.ts_state = self.root / "tailscale-state.json"
        self.ts_state.write_text("{}", encoding="utf-8")
        self.ts_log = self.root / "tailscale-log.jsonl"
        self.ts_log.write_text("", encoding="utf-8")

    def env(self, config=None, extra=None):
        env = os.environ.copy()
        env["PATH"] = str(self.bin) + os.pathsep + env.get("PATH", "")
        env["LOCALAI_HOME"] = str(self.home)
        env["LOCALAI_PROFILES"] = str(config or DEFAULT_CONFIG)
        env["FAKE_TS_STATE"] = str(self.ts_state)
        env["FAKE_TS_LOG"] = str(self.ts_log)
        if extra:
            env.update(extra)
        return env

    def run(self, args, config=None, extra=None):
        return subprocess.run(
            [sys.executable, str(CLI), *args],
            capture_output=True,
            text=True,
            env=self.env(config=config, extra=extra),
        )

    def mapping(self):
        return json.loads(self.ts_state.read_text(encoding="utf-8"))

    def set_mapping(self, data):
        self.ts_state.write_text(json.dumps(data), encoding="utf-8")

    def calls(self):
        lines = self.ts_log.read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines if line.strip()]

    def clear_log(self):
        self.ts_log.write_text("", encoding="utf-8")

    def server_state_path(self):
        return self.home / "server.json"


def ok(proc, args=None):
    assert proc.returncode == 0, (args, proc.returncode, proc.stdout, proc.stderr)
    return proc


def test_expose_and_status():
    c = Ctx()
    proc = ok(c.run(["start", "code", "--tailscale"]))
    assert c.mapping() == {"8088": "http://127.0.0.1:8088"}, c.mapping()
    assert "Tailnet: http://modelbox.tail1234.ts.net:8088/v1" in proc.stdout, proc.stdout
    assert any(
        call == ["serve", "--bg", "--http=8088", "http://127.0.0.1:8088"]
        for call in c.calls()
    ), c.calls()

    status = ok(c.run(["status"]))
    assert "model: cybertiel" in status.stdout, status.stdout
    assert "port: 8088" in status.stdout
    assert "tailscale: exposed on the tailnet" in status.stdout
    assert "not exposed" not in status.stdout

    c2 = Ctx()
    proc = ok(c2.run(["start", "spark26", "--tailscale"], extra={"FAKE_TS_DNS": "node42.example."}))
    assert "Tailnet: http://node42.example:8088/v1" in proc.stdout, proc.stdout
    status = ok(c2.run(["status"]))
    assert "model: spark26" in status.stdout


def test_no_tailscale_start_stop_never_calls_tailscale():
    c = Ctx()
    start = ok(c.run(["start", "spark26"]))
    assert "Tailnet:" not in start.stdout
    assert c.calls() == [], c.calls()
    assert c.mapping() == {}
    status = ok(c.run(["status"]))
    assert "model: spark26" in status.stdout
    assert "tailscale: not exposed" in status.stdout
    ok(c.run(["stop"]))
    assert c.calls() == []
    status = ok(c.run(["status"]))
    assert "status: not running" in status.stdout


def test_declarative_switch_and_removal():
    c = Ctx()
    ok(c.run(["start", "cybertiel", "--tailscale"]))
    assert "8088" in c.mapping()

    c.clear_log()
    ok(c.run(["start", "spark26"]))
    assert c.mapping() == {}, c.mapping()
    assert any(
        call == ["serve", "--http=8088", "off"] for call in c.calls()
    ), c.calls()
    assert not any(
        len(call) >= 3 and call[0] == "serve" and call[1] == "--bg"
        for call in c.calls()
    ), c.calls()
    status = ok(c.run(["status"]))
    assert "model: spark26" in status.stdout
    assert "tailscale: not exposed" in status.stdout

    ok(c.run(["start", "spark26", "--tailscale"]))
    assert "8088" in c.mapping()
    status = ok(c.run(["status"]))
    assert "tailscale: exposed on the tailnet" in status.stdout

    # The mapping vanished outside the CLI: declarative removal tolerates it.
    c.set_mapping({})
    c.clear_log()
    ok(c.run(["start", "talk"]))
    assert c.mapping() == {}
    assert any(call == ["serve", "--http=8088", "off"] for call in c.calls())
    status = ok(c.run(["status"]))
    assert "model: gemma" in status.stdout
    assert "tailscale: not exposed" in status.stdout


def test_serve_follows_same_lifecycle():
    c = Ctx()
    proc = ok(c.run(["serve", "talk", "--ctx", "4096", "--tailscale"]))
    assert "gemma" in proc.stdout
    assert "Tailnet:" in proc.stdout
    assert c.mapping() == {"8088": "http://127.0.0.1:8088"}
    status = ok(c.run(["status"]))
    assert "model: gemma" in status.stdout
    assert "tailscale: exposed on the tailnet" in status.stdout

    c.clear_log()
    ok(c.run(["serve", "talk", "--ctx=2048"]))
    assert c.mapping() == {}
    assert any(call == ["serve", "--http=8088", "off"] for call in c.calls())
    status = ok(c.run(["status"]))
    assert "tailscale: not exposed" in status.stdout


def test_stop_lifecycle_and_tolerance():
    c = Ctx()
    ok(c.run(["start", "cybertiel", "--tailscale"]))
    assert "8088" in c.mapping()
    ok(c.run(["stop"]))
    assert c.mapping() == {}
    assert "status: not running" in ok(c.run(["status"])).stdout

    ok(c.run(["start", "cybertiel", "--tailscale"]))
    c.set_mapping({})
    proc = ok(c.run(["stop"]))
    assert "Stopped cybertiel" in proc.stdout
    assert "status: not running" in ok(c.run(["status"])).stdout

    ok(c.run(["start", "cybertiel", "--tailscale"]))
    proc = ok(c.run(["stop"], extra={"FAKE_TS_FAIL_OFF": "daemon unreachable"}))
    assert "Stopped cybertiel" in proc.stdout
    assert proc.stderr.strip() != "", "expected a warning on stderr"
    assert "tailscale" in proc.stderr.lower() or "warning" in proc.stderr.lower()
    assert "status: not running" in ok(c.run(["status"])).stdout

    c.clear_log()
    proc = ok(c.run(["stop"]))
    assert "No model is running" in proc.stdout
    assert c.calls() == []

    ok(c.run(["start", "spark26"]))
    c.clear_log()
    ok(c.run(["stop"]))
    assert c.calls() == [], "stopping an unexposed server must not touch tailscale"


def test_expose_failure_leaves_no_exposed_state():
    c = Ctx()
    proc = c.run(["start", "cybertiel", "--tailscale"], extra={"FAKE_TS_FAIL_SERVE": "no permissions"})
    assert proc.returncode != 0, proc.stdout
    assert proc.stderr.strip() != ""
    assert c.mapping() == {}
    status = ok(c.run(["status"]))
    assert "tailscale: exposed on the tailnet" not in status.stdout

    c.clear_log()
    ok(c.run(["start", "cybertiel"]))
    assert c.calls() == [], "failed expose must not be recorded as exposed"

    c2 = Ctx()
    proc = c2.run(["start", "missing", "--tailscale"])
    assert proc.returncode != 0
    assert c2.calls() == []
    assert c2.mapping() == {}


def test_ask_and_models_do_not_touch_exposure():
    c = Ctx()
    ok(c.run(["start", "cybertiel", "--tailscale"]))
    mapping = c.mapping()
    c.clear_log()

    ask = ok(c.run(["ask", "code", "hello"]))
    plan = json.loads(ask.stdout)
    assert plan == {"model": "cybertiel", "prompt": "hello"}
    assert c.calls() == []
    assert c.mapping() == mapping
    status = ok(c.run(["status"]))
    assert "tailscale: exposed on the tailnet" in status.stdout

    models = ok(c.run(["models"]))
    assert "cybertiel" in models.stdout and "gemma" in models.stdout
    assert c.calls() == []
    assert c.mapping() == mapping


def test_port_comes_from_config():
    config = json.loads(DEFAULT_CONFIG.read_text(encoding="utf-8"))
    config["server"]["port"] = 9001
    path = Path(tempfile.mkdtemp(prefix="localai-ts-config-")) / "profiles.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    c = Ctx()
    proc = ok(c.run(["start", "spark26", "--tailscale"], config=path))
    assert c.mapping() == {"9001": "http://127.0.0.1:9001"}, c.mapping()
    assert "Tailnet: http://modelbox.tail1234.ts.net:9001/v1" in proc.stdout
    status = ok(c.run(["status"], config=path))
    assert "port: 9001" in status.stdout
    ok(c.run(["stop"], config=path))
    assert c.mapping() == {}


if __name__ == "__main__":
    test_expose_and_status()
    test_no_tailscale_start_stop_never_calls_tailscale()
    test_declarative_switch_and_removal()
    test_serve_follows_same_lifecycle()
    test_stop_lifecycle_and_tolerance()
    test_expose_failure_leaves_no_exposed_state()
    test_ask_and_models_do_not_touch_exposure()
    test_port_comes_from_config()
    print("ok")
