#!/bin/bash
set -eu
cd /app
cat > migrate.sh <<'SH'
#!/bin/bash
set -euo pipefail
cd /app

requests=$(python -I retire.py packages)
if [[ -n $requests ]]; then
  mapfile -t packages <<< "$requests"
  python -I packages.py "${packages[@]}"
fi
python -I retire.py finish
SH
cat > retire.py <<'PY'
from pathlib import Path
import shutil
import sys
import tomllib

# Short name: (backend ID, command, replacement package)
TOOLS = {
    "gh": ("github:cli/cli", "gh", "github-cli"),
    "ghui": ("github:tools/ghui", "ghui", "ghui"),
    "cloudflare": ("npm:@cloudflare/cli", "cf", "cloudflare-cli"),
    "node": ("core:node", "node", None),
    "kiro": ("binary:kiro/cli", "kiro-cli", None),
}
home = Path.home()
receipt = home / ".local/state/omarchy/mise.toml"
installs = home / ".local/share/mise/installs"
installed = home / ".local/state/packages/installed"
config = home / ".config/mise"
pins = config / "conf.d/retained.toml"


def stock(command):
    return f'#!/bin/bash\n# Omarchy CLI\nexec omarchy-mise-run {command} "$@"\n'.encode()


def read(path):
    if not path.exists():
        return {}
    with path.open("rb") as stream:
        return tomllib.load(stream)


def live(name, version, command):
    if not version or version in (".", "..") or "/" in version:
        return False
    slot = installs / name
    tree = slot / version
    binary = tree / "bin" / command
    return (not slot.is_symlink() and not tree.is_symlink()
            and not binary.parent.is_symlink() and not binary.is_symlink()
            and binary.is_file())


def plan():
    managed = read(receipt).get("managed", {})
    configs = [config / "config.toml", *(config / "conf.d").glob("*.toml")]
    declared = {key for path in configs for key in read(path).get("tools", {})}
    for name, (backend, command, package) in TOOLS.items():
        if name in declared or backend in declared:
            continue
        versions = [v for v in managed.get(backend, []) if live(name, v, command)]
        if versions:
            yield name, package, versions


def finish():
    additions = []
    for name, package, versions in plan():
        if package:
            for version in versions:
                shutil.rmtree(installs / name / version)
        else:
            additions.append(f'{name} = "{versions[0]}"\n')
    if additions:
        pins.parent.mkdir(parents=True, exist_ok=True)
        with pins.open("a", encoding="utf-8") as out:
            out.write("\n" if out.tell() else "[tools]\n")
            out.writelines(additions)

    for _, command, _ in TOOLS.values():
        wrapper = home / ".local/bin" / command
        if not wrapper.is_symlink() and wrapper.is_file() and wrapper.read_bytes() == stock(command):
            wrapper.unlink()
    receipt.unlink(missing_ok=True)


if sys.argv[1] == "packages":
    for _, package, _ in plan():
        if package and not (installed / package).exists():
            print(package)
elif sys.argv[1] == "finish":
    finish()
PY
