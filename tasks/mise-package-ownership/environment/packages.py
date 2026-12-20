"""Offline package service. Earlier additions survive a rejected batch."""
from pathlib import Path
import sys

state = Path.home() / ".local/state/packages"
installed = state / "installed"
installed.mkdir(parents=True, exist_ok=True)
with (state / "requests").open("a") as log:
    for name in sys.argv[1:]:
        if name not in {"github-cli", "ghui", "cloudflare-cli"}:
            sys.exit(f"Unknown package: {name}")
        log.write(name + "\n")
        if (state / "blocked" / name).exists():
            print(f"Package unavailable: {name}", file=sys.stderr)
            sys.exit(75)
        (installed / name).touch()
