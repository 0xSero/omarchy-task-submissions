"""Small offline snapshots of XKB levels 1 and 2 and Omarchy shortcuts."""
import os
import re
from dataclasses import dataclass
from pathlib import Path


def config_home():
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")


def read(path):
    return path.read_text() if path.exists() else ""


@dataclass(frozen=True)
class Keymap:
    keys: dict[int, tuple[str, str]]
    moves_letters: bool = False


@dataclass(frozen=True)
class Binding:
    action: str
    mods: str
    key: str
    description: str
    command: str


FAMILY = ("scale-up", "scale-down", "passwords")
FALLBACKS = ("period", "semicolon", "comma", "backslash")
DEFAULTS = (
    Binding("scale-up", "SUPER", "slash", "Monitor scaling up", "omarchy-hyprland-monitor-scaling up"),
    Binding("scale-down", "SUPER ALT", "slash", "Monitor scaling down", "omarchy-hyprland-monitor-scaling down"),
    Binding("passwords", "SUPER SHIFT", "slash", "Passwords", "omarchy-launch-1password"),
    Binding("transcode", "SUPER CTRL", "period", "Transcode", "omarchy-transcode"),
    Binding("fullscreen", "SUPER", "f", "Full screen", "hyprctl dispatch fullscreen 0"),
    Binding("files", "SUPER SHIFT", "f", "File manager", "omarchy-launch-files"),
    *(Binding(f"workspace-{i}", "SUPER", str(i), f"Switch to workspace {i}",
              f"hyprctl dispatch workspace {i}") for i in range(1, 10)),
    *(Binding(f"move-{i}", "SUPER SHIFT", str(i), f"Move window to workspace {i}",
              f"hyprctl dispatch movetoworkspace {i}") for i in range(1, 10)),
)


def modifiers(text):
    return frozenset(text.upper().split())


def symbol(text):
    name = text.strip().lower()
    return {"/": "slash", ".": "period", ";": "semicolon", ",": "comma",
            "\\": "backslash", "-": "minus", ":": "colon"}.get(name, name)


def user_chords(text):
    """Read the subset of bindings.conf used in this model."""
    for line in text.splitlines():
        match = re.match(r"^\s*bind[a-z]*\s*=\s*([^,]*),\s*([^,]+),", line, re.I)
        if match:
            yield modifiers(match[1]), symbol(match[2])


def render(key, defaults):
    """The generated file is sourced after defaults and before user bindings."""
    if key == "slash":
        return ""
    family = [b for b in defaults if b.action in FAMILY]
    lines = [f"unbind = {b.mods}, {b.key}" for b in family]
    lines += [f"bindd = {b.mods}, {key}, {b.description}, exec, {b.command}" for b in family]
    return "\n".join(lines) + "\n"


def number_row(others, shifted=False):
    return {i + 9: (other, str(i)) if shifted else (str(i), other)
            for i, other in enumerate(others.split(), 1)}


US = Keymap({
    **number_row("exclam at numbersign dollar percent asciicircum ampersand asterisk parenleft"),
    41: ("f", "F"), 47: ("semicolon", "colon"), 51: ("backslash", "bar"),
    59: ("comma", "less"), 60: ("period", "greater"), 61: ("slash", "question"),
})
BEPO = Keymap({
    **number_row("quotedbl guillemotleft guillemotright parenleft parenright at plus minus slash", True),
    42: ("comma", "semicolon"), 55: ("period", "colon"), 61: ("f", "F"),
}, moves_letters=True)
AZERTY = Keymap({
    **number_row("ampersand é quotedbl apostrophe parenleft minus è underscore ç", True),
    41: ("f", "F"), 58: ("comma", "question"), 59: ("semicolon", "period"),
    60: ("colon", "slash"), 61: ("exclam", "section"),
})
GERMAN = Keymap({
    **number_row("exclam quotedbl section dollar percent ampersand slash parenleft parenright"),
    41: ("f", "F"), 59: ("comma", "semicolon"), 60: ("period", "colon"),
    61: ("minus", "underscore"),
})
SPANISH = Keymap({**GERMAN.keys, 12: ("3", "periodcentered")})
SERBIAN = Keymap({**GERMAN.keys, 12: ("3", "numbersign"), 41: ("ф", "Ф")})
SERBIAN_LATIN = Keymap({**SERBIAN.keys, 41: ("f", "F")})
DVORAK = Keymap({
    **number_row("exclam at numbersign dollar percent asciicircum ampersand asterisk parenleft"),
    25: ("comma", "less"), 26: ("period", "greater"), 34: ("slash", "question"),
    51: ("backslash", "bar"), 52: ("semicolon", "colon"), 61: ("z", "Z"),
}, moves_letters=True)
# Only relevant keys are modeled. Some layouts share the same punctuation.
KEYMAPS = {
    ("us", ""): US, ("us", "dvorak"): DVORAK,
    ("fr", ""): AZERTY, ("fr", "bepo"): BEPO,
    ("de", ""): GERMAN, ("es", ""): SPANISH,
    ("rs", ""): SERBIAN, ("rs", "latin"): SERBIAN_LATIN, ("rs", "latinunicode"): SERBIAN_LATIN,
}
