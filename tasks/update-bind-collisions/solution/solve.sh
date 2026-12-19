#!/bin/bash
# Reference fix: user config only, stock files under /usr/share/omarchy untouched.
set -eu
python3 - <<'PY'
from pathlib import Path

hypr = Path("/home/demo/.config/hypr")

# 1. Bindings: a personal bind that takes over a key must replace what is there
#    (unbind first, which rebind() does). Two keys collided with defaults:
#    SUPER+SHIFT+T (Activity moved there in the update) and SUPER+ALT+RETURN
#    (stock Tmux; ours was added with a raw hl.bind). SUPER + mouse:272 stays an
#    added, non-consuming bind next to the stock Super+drag move.
b = hypr / "bindings.lua"
text = b.read_text()
replacements = {
    'o.bind("SUPER + Z", "btop", { tui = "btop" })':
        'rebind("SUPER + Z", "btop", { tui = "btop" })',
    'o.bind("SUPER + SHIFT + T", "Typora toggle",':
        'rebind("SUPER + SHIFT + T", "Typora toggle",',
    'hl.bind("SUPER + ALT + RETURN", hl.dsp.exec_cmd("omarchy-launch-terminal-tmux"), { description = "Tmux" })':
        'rebind("SUPER + ALT + RETURN", "Tmux", { omarchy = "terminal-tmux" })',
}
for old, new in replacements.items():
    assert text.count(old) == 1, old
    text = text.replace(old, new)
b.write_text(text)

# 2. Gestures: Omarchy now ships 3-finger up/down. Unset just those two before
#    adding ours, leaving the other stock gestures (4-finger) in place.
i = hypr / "input.lua"
text = i.read_text()
anchor = '  -- Three fingers up: fullscreen the window under the cursor.\n'
assert text.count(anchor) == 1
unset = ('  -- Omarchy\'s default gestures bind 3-finger up/down; unset them so ours win.\n'
         '  hl.gesture({ fingers = 3, direction = "up", action = "unset" })\n'
         '  hl.gesture({ fingers = 3, direction = "down", action = "unset" })\n')
i.write_text(text.replace(anchor, unset + anchor))
PY
