"""Omarchy launcher removal in an offline shell session."""
from pathlib import Path
import re


def parse_desktop_entry(path):
    fields = {}
    for line in Path(path).read_text().splitlines():
        key, sep, value = line.partition("=")
        if sep:
            fields.setdefault(key, value)
    return fields


def plugin_owner_for_desktop(desktop_file, home_dir, plugins_dir):
    """Best-effort owner hint for the launcher."""
    command = parse_desktop_entry(desktop_file).get("Exec", "")
    prefix = str(plugins_dir) + "/"
    if prefix in command:
        return command.split(prefix, 1)[1].split("/", 1)[0]
    return None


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

    command = parse_desktop_entry(desktop).get("Exec", "")
    if "omarchy-launch-webapp" in command or "omarchy-webapp-handler" in command:
        handlers["webapp"](name)
    elif re.search(r"(^|\s)(\$TERMINAL|xdg-terminal-exec)\s+.*-e(\s|$)", command):
        handlers["tui"](name)
    elif folder == user:
        desktop.unlink()
        handlers["update-desktop-database"](str(user))
    elif not handlers["pacman"](str(desktop)) and not handlers["flatpak"](name):
        return 1
    return 0
