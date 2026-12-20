#!/bin/bash
set -eu

python3 - <<'PY'
from pathlib import Path

path = Path("/app/home/.config/hypr/hyprland.lua")
text = path.read_text()
needle = 'dofile((os.getenv("OMARCHY_PATH") or "/app/omarchy") .. "/default/hypr/bootstrap.lua")\n'
assert needle in text, "Expected bootstrap line in hyprland.lua"
workaround = (
    needle
    + '\n-- Work around Omarchy 4.5 startup-cursor crash (omacom/omarchy#16319).\n'
    + 'package.loaded["default.hypr.startup-cursor"] = true\n'
)
path.write_text(text.replace(needle, workaround, 1))
PY
