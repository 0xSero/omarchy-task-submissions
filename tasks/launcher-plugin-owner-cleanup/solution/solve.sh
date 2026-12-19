#!/bin/bash
set -eu
cat > /app/lib/launcher_owner.py <<'PY'
"""Omarchy launcher removal in an offline shell session."""
import json
from pathlib import Path
import re
import shlex
import shutil


BUILTINS = Path("/usr/share/omarchy/shell/plugins")


def parse_desktop_entry(path):
    fields = {}
    active = False
    for raw in Path(path).read_text().splitlines():
        line = raw.strip()
        if line.startswith("[") and line.endswith("]"):
            active = line == "[Desktop Entry]"
        elif active and line and not line.startswith("#"):
            key, sep, value = line.partition("=")
            if sep and key.strip():
                fields.setdefault(key.strip(), value.strip())
    return fields


def command_words(command):
    try:
        words = shlex.split(command)
        while words:
            if words[0] in ("env", "/usr/bin/env"):
                words = words[1:]
                while words and re.match(r"[A-Za-z_][A-Za-z0-9_]*=", words[0]):
                    words.pop(0)
            elif (len(words) >= 3 and words[0] in ("sh", "/bin/sh")
                  and words[1] == "-c"):
                words = shlex.split(words[2])
                if words[:1] == ["exec"]:
                    words = words[1:]
            else:
                return words
    except ValueError:
        pass
    return []


def special_handler(words):
    if words:
        program = Path(words[0]).name
        if program in ("omarchy-launch-webapp", "omarchy-webapp-handler"):
            return "webapp"
        if program in ("$TERMINAL", "xdg-terminal-exec") and "-e" in words[1:]:
            return "tui"
    return None


def owner_of_program(program, home, plugins):
    for prefix in ("~/", "$HOME/"):
        if program.startswith(prefix):
            program = str(home) + program[len(prefix) - 1:]
            break
    path = Path(program)
    # Identify the installation by its spelling before following a dev link.
    if not path.is_absolute() or ".." in path.parts or not path.is_relative_to(plugins):
        return None
    parts = path.relative_to(plugins).parts
    if len(parts) < 2:
        return None
    ident = parts[0]
    if ".." in ident or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", ident):
        return None

    try:
        root = (plugins / ident).resolve(strict=True)
        target = path.resolve(strict=True)
        if (root.is_dir() and target.is_file() and target.is_relative_to(root)
                and not root.is_relative_to(BUILTINS) and not target.is_relative_to(BUILTINS)):
            return ident
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def plugin_owner_for_desktop(desktop_file, home_dir, plugins_dir):
    desktop = Path(desktop_file)
    if desktop.is_symlink() or not desktop.is_file():
        return None
    fields = parse_desktop_entry(desktop)
    words = command_words(fields.get("Exec", ""))
    if special_handler(words):
        return None
    for argv in (words, command_words(fields.get("TryExec", ""))):
        if argv:
            owner = owner_of_program(argv[0], Path(home_dir), Path(plugins_dir))
            if owner:
                return owner
    return None


def disable_plugin(config, owner):
    if not config.exists():
        return
    data = json.loads(config.read_text())

    def keep(item):
        return (item.get("id") if isinstance(item, dict) else item) != owner

    for key in ("enabledPlugins", "plugins"):
        section = data.get(key)
        if isinstance(section, list):
            data[key] = list(filter(keep, section))
        elif isinstance(section, dict):
            section.pop(owner, None)
    layout = data.get("bar", {}).get("layout", {})
    for slot, widgets in layout.items():
        if isinstance(widgets, list):
            layout[slot] = list(filter(keep, widgets))
    config.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def remove_launcher_entry(desktop_id, entry_name, env, confirm_fn, handlers):
    if (desktop_id in ("", ".", "..", ".desktop") or desktop_id.startswith("-")
            or "/" in desktop_id or "\n" in desktop_id):
        return 1
    name = desktop_id.removesuffix(".desktop")
    home = Path(env["HOME"])
    user = Path(env.get("XDG_DATA_HOME") or home / ".local/share") / "applications"
    roots = env.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    dirs = [user] + [Path(root) / "applications" for root in roots.split(":") if root]
    for folder in dirs:
        desktop = folder / (name + ".desktop")
        if desktop.is_file():
            break
    else:
        return 1

    route = special_handler(command_words(parse_desktop_entry(desktop).get("Exec", "")))
    if route:
        handlers[route](name)
        return 0
    if folder != user:
        return 0 if handlers["pacman"](str(desktop)) or handlers["flatpak"](name) else 1

    plugins = home / ".config/omarchy/plugins"
    owner = plugin_owner_for_desktop(desktop, home, plugins)
    if owner:
        if not confirm_fn(owner, entry_name or name):
            return 1
        # Discover all siblings while their executable paths still resolve.
        launchers = [f for f in user.glob("*.desktop")
                     if plugin_owner_for_desktop(f, home, plugins) == owner]
        disable_plugin(plugins.parent / "shell.json", owner)
        installation = plugins / owner
        if installation.is_symlink():
            installation.unlink()
        else:
            shutil.rmtree(installation)
        for launcher in launchers:
            launcher.unlink()
        handlers["shell-plugin-remove"](owner)
    else:
        desktop.unlink()
    handlers["update-desktop-database"](str(user))
    return 0
PY
