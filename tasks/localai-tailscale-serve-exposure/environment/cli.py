#!/usr/bin/env python3
"""localai server lifecycle CLI (no tailscale exposure yet)."""

import json
import os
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


def command_start(config, command, args):
    if not args:
        raise CliError("missing model")
    profile = resolve(config, args[0])
    if profile is None:
        raise CliError(f"unknown model: {args[0]}")
    port = int(config.get("server", {}).get("port", 8088))
    ctx = profile.get("context")
    i = 1
    while i < len(args):
        arg = args[i]
        if arg == "--ctx":
            if i + 1 >= len(args):
                raise CliError("missing value for --ctx")
            try:
                ctx = int(args[i + 1])
            except ValueError:
                raise CliError("--ctx must be an integer")
            if ctx <= 0:
                raise CliError("--ctx must be positive")
            i += 2
        else:
            raise CliError(f"unknown option: {arg}")
    save_state({"model": profile["id"], "port": port})
    print(f"Started {profile['id']} on port {port}")
    return 0


def command_stop(args):
    state = load_state()
    if state is None:
        print("No model is running")
        return 0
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
            return command_stop(rest)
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
