#!/bin/bash
set -euo pipefail
cd /app

cat > bin/omarchy-agent-account-dispatch <<'DISPATCH'
#!/bin/bash
set -euo pipefail
dir="$HOME/.local/state/omarchy/agent-accounts/bin"
agents=("$@")
(( $# )) || agents=(claude codex grok)
tmp=""
trap 'if [[ -n $tmp ]]; then rm -f -- "$tmp"; fi' EXIT

for agent in "${agents[@]}"; do
  case $agent in
    claude|codex|grok) ;;
    *) continue ;;
  esac
  if omarchy-agent-account-exec --resolve "$agent" >/dev/null; then
    mkdir -p "$dir"
    tmp=$(mktemp "$dir/.$agent.XXXXXXXX")
    printf '#!/bin/bash\nexec omarchy-agent-account-exec %s "$@"\n' "$agent" > "$tmp"
    chmod 755 "$tmp"
    mv -fT -- "$tmp" "$dir/$agent"
    tmp=""
  else
    rm -f -- "$dir/$agent"
  fi
done
DISPATCH

cat > bin/omarchy-agent-account-exec <<'EXEC'
#!/bin/bash
set -euo pipefail
probe=false
if [[ ${1:-} == --resolve ]]; then
  probe=true
  shift
fi
case ${1:-} in
  claude) account_env=CLAUDE_CONFIG_DIR ;;
  codex)  account_env=CODEX_HOME ;;
  grok)   account_env=GROK_HOME ;;
  *) echo "Expected claude, codex or grok" >&2; exit 1 ;;
esac
provider=$1
shift

# Installation and invocation must agree, even under a different HOME.
dispatchers="$HOME/.local/state/omarchy/agent-accounts/bin"
IFS=: read -r -a dirs <<< "$PATH"
binary=""
clean=()
for dir in "${dirs[@]}"; do
  [[ -n $dir ]] || continue
  physical=$(realpath -m -- "$dir") || continue
  case $physical in
    */omarchy/agent-accounts/bin) continue ;;
  esac
  clean+=("$dir")
  file="$dir/$provider"
  if [[ -z $binary && -f $file && -x $file ]]; then
    binary=$file
  fi
done
if $probe; then
  [[ -n $binary ]]
  exit
fi
if [[ -z $binary ]]; then
  rm -f -- "$dispatchers/$provider"
  echo "$provider: command not found" >&2
  exit 127
fi

home=${!account_env:-}
if [[ -z $home ]]; then
  home=$(omarchy-agent-account-state home "$provider")
fi
export "$account_env=$home" "OMARCHY_AGENT_${provider^^}_HOME=$home"
IFS=:
export PATH="$dispatchers:${clean[*]}"
exec "$binary" "$@"
EXEC

cat > bin/omarchy-agent-account-threshold <<'THRESHOLD'
#!/bin/bash
set -euo pipefail
case ${1:-} in
  claude|codex|grok) provider=$1; shift ;;
  *) provider=$(omarchy-default-agent) ;;
esac
case $provider in
  claude|codex|grok) ;;
  *) echo "Expected a supported default agent or an explicit provider" >&2; exit 1 ;;
esac
exec omarchy-agent-account-state threshold "$provider" "$@"
THRESHOLD
chmod +x bin/omarchy-agent-account-{dispatch,exec,threshold}

cat > lib/account_state.py <<'PY'
"""Small offline account store shared by the shell commands and usage collector."""
import fcntl
import json
import os
import re
import tempfile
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


def publish(path, content):
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "wb") as stream:
            if path.name == LOGIN:
                os.fchmod(stream.fileno(), 0o600)
            stream.write(content)
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


@contextmanager
def edit(provider):
    path = registry_path(provider)
    path.parent.mkdir(parents=True, exist_ok=True)
    # The registry inode changes at each commit. Coordinate on a stable sibling.
    with (path.parent / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        data = load(provider)
        yield data
        publish(path, json.dumps(data, indent=2).encode())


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
    if not re.fullmatch(r"0*([1-9][0-9]?|100)", str(value)):
        raise ValueError("Expected a percentage from 1 to 100")
    with edit(provider) as data:
        data["threshold"] = int(str(value).lstrip("0"))
        return data["threshold"]


def candidate(data):
    others = (a for a in data["accounts"]
              if a["id"] != data["active"] and a["id"] not in RESERVED_IDS
              and a["enabled"] and a["usage"] < data["threshold"]
              and Path(a["home"]).is_dir())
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
        outgoing = Path(find(data, data["active"])["home"]) / LOGIN
        new_login = incoming.read_bytes()
        publish(outgoing, live.read_bytes())
        publish(live, new_login)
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
        if target and data["auto_switch"]:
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
PY
