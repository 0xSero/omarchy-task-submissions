"""Small offline account store shared by the shell commands and usage collector."""
import json
import sys
from contextlib import contextmanager
from pathlib import Path

PROVIDERS = {"claude", "codex", "grok"}
SEATED = {"claude"}
RESERVED_IDS = {"next", "add", "primary"} | PROVIDERS
ROOT = Path.home() / ".local/state/omarchy/agents/accounts"
LOGIN = ".credentials.json"


def registry_path(provider):
    if provider not in PROVIDERS:
        raise ValueError("Unsupported provider")
    return ROOT / provider / "registry.json"


def load(provider):
    path = registry_path(provider)
    if path.exists():
        return json.loads(path.read_text())
    main = {"id": "main", "home": str(Path.home() / f".{provider}"),
            "usage": 0, "enabled": True}
    return {"active": "main", "threshold": 95, "auto_switch": False, "accounts": [main]}


@contextmanager
def edit(provider):
    path = registry_path(provider)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = load(provider)
    yield data
    with path.open("w") as stream:
        json.dump(data, stream, indent=2)


def find(data, account_id):
    for account in data["accounts"]:
        if account["id"] == account_id:
            return account
    raise ValueError("Unknown account")


def home(provider):
    data = load(provider)
    if provider in SEATED:
        return Path.home() / f".{provider}"
    return Path(find(data, data["active"])["home"])


def threshold(provider, value=None):
    if value is None:
        return load(provider)["threshold"]
    with edit(provider) as data:
        data["threshold"] = int(value)
        return data["threshold"]


def candidate(data):
    others = [a for a in data["accounts"] if a["id"] != data["active"]]
    return min(others, key=lambda a: a["usage"], default=None)


def select_failover(provider):
    target = candidate(load(provider))
    return target["id"] if target else None


def activate(provider, data, target):
    if target["id"] == data["active"]:
        return
    if provider in SEATED:
        live = Path.home() / f".{provider}" / LOGIN
        incoming = Path(target["home"]) / LOGIN
        live.write_bytes(incoming.read_bytes())
    data["active"] = target["id"]


def use(provider, account_id):
    with edit(provider) as data:
        activate(provider, data, find(data, account_id))
        return data["active"]


def evaluate_usage(provider, account_id, percent):
    if not 0 <= percent <= 100:
        raise ValueError("Invalid usage")
    with edit(provider) as data:
        find(data, account_id)["usage"] = percent
        notify = account_id == data["active"] and percent >= data["threshold"]
        target = candidate(data) if notify else None
        if target:
            activate(provider, data, target)
        return {"notify": notify, "candidate": target["id"] if target else None,
                "active": data["active"]}


def main(command, provider, *args):
    if command == "home" and not args:
        print(home(provider))
    elif command == "registry" and not args:
        print(json.dumps(load(provider)))
    elif command == "threshold" and len(args) <= 1:
        print(threshold(provider, *args))
    elif command == "use" and len(args) == 1:
        print(use(provider, *args))
    elif command == "select" and not args:
        print(json.dumps(select_failover(provider)))
    elif command == "usage" and len(args) == 2:
        print(json.dumps(evaluate_usage(provider, args[0], int(args[1]))))
    else:
        raise ValueError("Invalid account command")


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except (ValueError, OSError, TypeError) as error:
        sys.exit(str(error))
