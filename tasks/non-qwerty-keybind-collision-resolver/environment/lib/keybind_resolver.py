"""Generate a Hyprland include on keyboard setup and on layout changes."""
from pathlib import Path

from lib.keyboard_config import selected
from lib.model import DEFAULTS, FAMILY, config_home, modifiers, read, render, user_chords


def resolve(primary, keymap, defaults, user_text):
    layout, variant = primary
    key = "slash"
    if layout in {"de", "es", "fr", "rs"}:
        key = "code:61"
    occupied = set(user_chords(user_text))
    occupied.update((modifiers(b.mods), b.key) for b in defaults if b.action not in FAMILY)
    if (modifiers("SUPER"), key) in occupied:
        key = "period"
    return key


def sync(keymaps, defaults=DEFAULTS, etc=Path("/etc")):
    primary = selected(etc)[0]
    hypr = config_home() / "hypr"
    key = resolve(primary, keymaps[primary], defaults, read(hypr / "bindings.conf"))
    hypr.mkdir(parents=True, exist_ok=True)
    with (hypr / "omarchy-layout-binds.conf").open("a") as out:
        out.write(render(key, defaults))
    return key
