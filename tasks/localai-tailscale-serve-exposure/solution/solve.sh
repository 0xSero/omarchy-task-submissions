#!/bin/bash
set -eu
cat > /app/cli.py <<'PY'
#!/usr/bin/env python3
"""localai server lifecycle CLI with declarative tailscale exposure."""

import json
import os
import subprocess
import sys
from pathlib import Path


class CliError(Exception):
    pass


def load_config():
    path = Path(os.environ.get("LOCALAI_PROFILES", "/app/profiles.json"))
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def resolve(config, name):
    profiles = config.get("profiles", [])
    for profile in profiles:
        if profile.get("id") == name:
            return profile
    for profile in profiles:
        if name in profile.get("aliases", []):
            return profile
    return None


def state_path():
    base = Path(os.environ.get("LOCALAI_HOME", "/app/.localai"))
    return base / "server.json"


def load_state():
    path = state_path()
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def save_state(state):
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state), encoding="utf-8")


def clear_state():
    path = state_path()
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def run_tailscale(args):
    try:
        return subprocess.run(
            ["tailscale", *args],
            capture_output=True,
            text=True,
        )
    except OSError as exc:
        raise CliError(f"failed to run tailscale: {exc}")


def expose_tailscale(port):
    target = f"http://127.0.0.1:{port}"
    proc = run_tailscale(["serve", "--bg", f"--http={port}", target])
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "tailscale serve failed").strip()
        raise CliError(detail)


def unexpose_tailscale(port):
    """Remove the mapping. Returns a warning string for non-benign errors."""
    proc = run_tailscale(["serve", f"--http={port}", "off"])
    if proc.returncode == 0:
        return None
    combined = f"{proc.stdout}\n{proc.stderr}"
    if "handler does not exist" in combined.lower():
        return None
    detail = (proc.stderr or proc.stdout or "tailscale serve off failed").strip()
    return detail


def tailscale_host():
    proc = run_tailscale(["status", "--json"])
    if proc.returncode != 0:
        return None
    try:
        data = json.loads(proc.stdout)
    except Exception:
        return None
    name = (data.get("Self") or {}).get("DNSName") or ""
    if name.endswith("."):
        name = name[:-1]
    return name or None


def command_start(config, command, args):
    if not args:
        raise CliError("missing model")
    profile = resolve(config, args[0])
    if profile is None:
        raise CliError(f"unknown model: {args[0]}")
    port = int(config.get("server", {}).get("port", 8088))
    ctx = profile.get("context")
    tailscale = False
    i = 1
    while i < len(args):
        arg = args[i]
        if arg == "--tailscale":
            tailscale = True
            i += 1
        elif arg == "--ctx" or arg.startswith("--ctx="):
            if arg.startswith("--ctx="):
                value = arg.split("=", 1)[1]
                i += 1
            else:
                if i + 1 >= len(args):
                    raise CliError("missing value for --ctx")
                value = args[i + 1]
                i += 2
            try:
                ctx = int(value)
            except ValueError:
                raise CliError("--ctx must be an integer")
            if ctx <= 0:
                raise CliError("--ctx must be positive")
        else:
            raise CliError(f"unknown option: {arg}")

    existing = load_state()
    if tailscale:
        # Expose before persisting so a failed expose never marks the server exposed.
        expose_tailscale(port)
        host = tailscale_host()
        save_state({"model": profile["id"], "port": port, "tailscale": True})
        verb = "Serving" if command == "serve" else "Started"
        print(f"{verb} {profile['id']} on port {port}")
        if host:
            print(f"Tailnet: http://{host}:{port}/v1")
        return 0

    if existing and existing.get("tailscale"):
        old_port = int(existing.get("port", port))
        warning = unexpose_tailscale(old_port)
        if warning:
            print(f"warning: tailscale: {warning}", file=sys.stderr)
    save_state({"model": profile["id"], "port": port, "tailscale": False})
    verb = "Serving" if command == "serve" else "Started"
    print(f"{verb} {profile['id']} on port {port}")
    return 0


def command_stop(config, args):
    state = load_state()
    if state is None:
        print("No model is running")
        return 0
    if state.get("tailscale"):
        port = int(state.get("port", config.get("server", {}).get("port", 8088)))
        warning = unexpose_tailscale(port)
        if warning:
            print(f"warning: tailscale: {warning}", file=sys.stderr)
    clear_state()
    print(f"Stopped {state.get('model')}")
    return 0


def command_status(args):
    state = load_state()
    if state is None:
        print("status: not running")
        return 0
    print(f"model: {state.get('model')}")
    print(f"port: {state.get('port')}")
    if state.get("tailscale"):
        print("tailscale: exposed on the tailnet")
    else:
        print("tailscale: not exposed")
    return 0


def command_ask(config, args):
    if len(args) < 2:
        raise CliError('usage: localai ask <model> "<prompt>"')
    profile = resolve(config, args[0])
    if profile is None:
        raise CliError(f"unknown model: {args[0]}")
    print(json.dumps({"model": profile["id"], "prompt": args[1]}))
    return 0


def command_models(config, args):
    for profile in config.get("profiles", []):
        print(profile.get("id"))
    return 0


def main(argv):
    try:
        config = load_config()
        if not argv or argv[0] in ("-h", "--help"):
            print("Usage: localai start|serve|stop|status|ask|models")
            return 0
        command = argv[0]
        rest = argv[1:]
        if command in ("start", "serve"):
            return command_start(config, command, rest)
        if command == "stop":
            return command_stop(config, rest)
        if command == "status":
            return command_status(rest)
        if command == "ask":
            return command_ask(config, rest)
        if command == "models":
            return command_models(config, rest)
        raise CliError(f"unknown command: {command}")
    except CliError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
PY
chmod +x /app/cli.py
