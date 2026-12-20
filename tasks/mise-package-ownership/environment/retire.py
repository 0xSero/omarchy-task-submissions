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


def plan():
    managed = read(receipt).get("managed", {})
    tools = read(config / "config.toml").get("tools", {})
    for name, (backend, command, package) in TOOLS.items():
        versions = managed.get(backend, [])
        if versions and tools.get(name) != versions[0]:
            yield name, package, versions


def finish():
    additions = []
    for name, package, versions in plan():
        if package:
            for version in versions:
                tree = installs / name / version
                if tree.is_dir() and not tree.is_symlink():
                    shutil.rmtree(tree)
        else:
            additions.append(f'{name} = "{versions[0]}"\n')
    if additions:
        pins.parent.mkdir(parents=True, exist_ok=True)
        with pins.open("a", encoding="utf-8") as out:
            out.write("\n" if out.tell() else "[tools]\n")
            out.writelines(additions)

    for _, command, _ in TOOLS.values():
        wrapper = home / ".local/bin" / command
        if wrapper.is_file() and b"omarchy-mise-run" in wrapper.read_bytes():
            wrapper.unlink()
    receipt.unlink(missing_ok=True)


if sys.argv[1] == "packages":
    for _, package, _ in plan():
        if package:
            print(package)
elif sys.argv[1] == "finish":
    finish()
