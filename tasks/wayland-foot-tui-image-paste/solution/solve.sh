#!/bin/bash
set -eu

script_dir="$(cd "$(dirname "$0")" && pwd)"

cat > /app/foot.ini <<'INI'
[main]
font=monospace:size=11
term=xterm-256color

[key-bindings]
clipboard-copy=Control+Shift+c XF86Copy
clipboard-paste=Control+Shift+v XF86Paste

[text-bindings]
\x1b[27;8;118~ = Mod4+v
INI

python3 "${script_dir}/patch_tui.py"
make -C /app
