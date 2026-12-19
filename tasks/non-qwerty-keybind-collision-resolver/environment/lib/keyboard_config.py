"""Read Omarchy's keyboard choices and probe Right Alt via an injected runner."""
import re
from pathlib import Path

from lib.model import config_home, read


def values(path):
    result = {}
    for line in read(path).splitlines():
        key, sep, value = line.partition("=")
        if sep:
            result[key.strip()] = value.strip().strip('"')
    return result


def selected(etc=Path("/etc")):
    settings = values(config_home() / "omarchy/keyboard-layouts")
    if "XKBLAYOUT" not in settings:
        settings = values(etc / "vconsole.conf")

    override = values(etc / "omarchy/input-method").get("XKB_LAYOUT")
    if override in {"kr", "kr:kr104", "la"}:
        layout, _, variant = override.partition(":")
        return [(layout, variant)]

    layouts = settings.get("XKBLAYOUT", "us").split(",")
    variants = [v for v in settings.get("XKBVARIANT", "").split(",") if v]
    return [(layout, variants[i] if i < len(variants) else "")
            for i, layout in enumerate(layouts)]


def detect_altgr(selected, fcitx_profile_text, xkbcli_runner):
    entries = list(selected)
    for name in re.findall(r"Name\s*=\s*keyboard-(\S+)", fcitx_profile_text):
        layout, _, variant = name.partition("-")
        entries.append((layout, variant))

    for layout, variant in entries:
        if "ISO_Level3_Shift" in xkbcli_runner(layout, variant):
            return True
    return False
