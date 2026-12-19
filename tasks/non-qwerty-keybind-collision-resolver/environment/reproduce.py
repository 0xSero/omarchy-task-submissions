#!/usr/bin/env python3
"""Show the Bépo scaling collisions without touching desktop configuration."""
from lib.keybind_resolver import resolve
from lib.model import BEPO, DEFAULTS, symbol


def physical(key):
    if key.startswith("code:"):
        return int(key[5:])
    return next(code for code, levels in BEPO.keys.items() if symbol(key) in map(symbol, levels))


def show(label, key):
    code = physical(key)
    base, shifted = BEPO.keys[code]
    print(f"{label}  SUPER + {key} uses code:{code} ({base}, Shift gives {shifted})")
    for binding in DEFAULTS:
        if binding.action in {"workspace-9", "fullscreen"} and physical(binding.key) == code:
            print(f"  Collides with {binding.description} (SUPER + {binding.key})")


if __name__ == "__main__":
    print("French Bépo · Monitor scaling up")
    show("Default ", "/")
    show("Resolver", resolve(("fr", "bepo"), BEPO, DEFAULTS, ""))
    print("Expected  SUPER + period leaves workspace 9 and full screen available.")
