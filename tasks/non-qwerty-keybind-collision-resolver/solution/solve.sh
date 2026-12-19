#!/bin/bash
set -eu
cat > /app/lib/keyboard_config.py <<'PY'
"""Read Omarchy's keyboard choices and probe Right Alt via an injected runner."""
import re
from pathlib import Path

from lib.model import config_home, read


def values(path):
    result = {}
    for line in read(path).splitlines():
        key, sep, value = line.partition("#")[0].partition("=")
        if sep:
            value = value.strip()
            if len(value) >= 2 and value[0] in "\"'" and value[-1] == value[0]:
                value = value[1:-1]
            result[key.strip()] = value.strip()
    return result


def selected(etc=Path("/etc")):
    settings = values(config_home() / "omarchy/keyboard-layouts")
    if "XKBLAYOUT" not in settings:
        settings = values(etc / "vconsole.conf")
        if settings.get("XKBLAYOUT", "us") == "us" and not settings.get("XKBVARIANT"):
            override = values(etc / "omarchy/input-method").get("XKB_LAYOUT")
            if override in {"kr", "kr:kr104", "la"}:
                layout, _, variant = override.partition(":")
                return [(layout, variant)]

    layouts = settings.get("XKBLAYOUT", "us").split(",")
    variants = settings.get("XKBVARIANT", "").split(",")
    return [(layout.strip(), variants[i].strip() if i < len(variants) else "")
            for i, layout in enumerate(layouts)]


def detect_altgr(selected, fcitx_profile_text, xkbcli_runner):
    entries = list(selected)
    for line in fcitx_profile_text.splitlines():
        match = re.fullmatch(r"\s*Name\s*=\s*keyboard-(\S+)\s*", line)
        if match:
            layout, _, variant = match[1].partition("-")
            entries.append((layout, variant))

    found = False
    for layout, variant in dict.fromkeys(entries):
        if (layout, variant) == ("us", ""):
            continue
        if not re.fullmatch(r"[A-Za-z0-9_]+", layout):
            continue
        if not re.fullmatch(r"[A-Za-z0-9_-]*", variant):
            continue
        keymap = xkbcli_runner(layout, variant)
        if re.search(r"\bkey\s+<RALT>\s*\{[^}]*(?a:\bISO_Level3_Shift\b)", keymap):
            found = True
    return found
PY

cat > /app/lib/keybind_resolver.py <<'PY'
"""Generate a Hyprland include on keyboard setup and on layout changes."""
from pathlib import Path

from lib.keyboard_config import selected
from lib.model import (
    DEFAULTS, FALLBACKS, FAMILY, config_home, modifiers, read, render, symbol, user_chords,
)


def resolve(primary, keymap, defaults, user_text):
    layout, variant = primary
    # Index aliases at both levels, including the underlying shifted workspace digits.
    physical = {}
    for code, levels in keymap.keys.items():
        physical[f"code:{code}"] = code
        for name in levels:
            physical[symbol(name)] = code

    family_mods = {modifiers(b.mods) for b in defaults if b.action in FAMILY}
    blocked = {physical.get(digit) for digit in "123456789"}
    chords = set(user_chords(user_text))
    chords.update((modifiers(b.mods), symbol(b.key)) for b in defaults if b.action not in FAMILY)
    blocked.update(physical.get(name) for mods, name in chords if mods in family_mods)

    latin = variant.startswith("latin") and not variant.startswith("latinunicode")
    allow_61 = (layout != "rs" or latin) and not keymap.moves_letters

    def safe_code(code):
        if code not in keymap.keys or code in blocked:
            return False
        if code == 61 and not allow_61:
            return False
        base = keymap.keys[code][0]
        return not (len(base) == 1 and base.isalpha())

    def unshifted(name):
        code = physical.get(name)
        return code is not None and symbol(keymap.keys[code][0]) == name

    if unshifted("slash"):
        if physical["slash"] not in blocked:
            return "slash"
    elif safe_code(61):
        return "code:61"

    for name in FALLBACKS:
        code = physical.get(name)
        if unshifted(name) and code not in blocked:
            return name
        if safe_code(code):
            return f"code:{code}"
    raise ValueError("No free shortcut for scaling and Passwords")


def sync(keymaps, defaults=DEFAULTS, etc=Path("/etc")):
    primary = selected(etc)[0]
    hypr = config_home() / "hypr"
    key = resolve(primary, keymaps[primary], defaults, read(hypr / "bindings.conf"))
    hypr.mkdir(parents=True, exist_ok=True)
    (hypr / "omarchy-layout-binds.conf").write_text(render(key, defaults))
    return key
PY
