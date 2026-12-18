#!/bin/bash
set -euo pipefail

python3 - <<'PY'
from pathlib import Path

path = Path("/app/omarchy/bin/omarchy-restart-shell")
text = path.read_text()

anchor = """deadline=$((SECONDS + 30))
while (( SECONDS < deadline )) && [[ -n $(omarchy_shell_pids) ]]; do
  sleep 0.1
done
"""

addition = """
# A frozen shell never answers those kills, and the fresh one refuses to start
# beside it. Its launcher stands down first, or it relaunches what is killed.
for pid in $(omarchy_shell_pids); do
  (( pid > 1 )) || continue
  launcher=$(awk '/^PPid:/ { print $2 }' "/proc/$pid/status")
  [[ $(tr '\\0' ' ' <"/proc/$launcher/cmdline") == *"/omarchy-launch-shell "* ]] && kill -TERM "$launcher"
  kill -KILL "$pid"
done 2>/dev/null

deadline=$((SECONDS + 5))
while (( SECONDS < deadline )) && [[ -n $(omarchy_shell_pids) ]]; do
  sleep 0.1
done
"""

assert anchor in text, "Expected wait loop anchor not found in omarchy-restart-shell"
path.write_text(text.replace(anchor, anchor + addition, 1))
PY

chmod 0755 /app/omarchy/bin/omarchy-restart-shell
bash -n /app/omarchy/bin/omarchy-restart-shell
