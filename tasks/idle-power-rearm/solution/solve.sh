#!/bin/bash
set -euo pipefail
# The shell's idle monitor never fires again once its timeout changes while it
# runs. After writing new timeouts, wait until the shell has reloaded them,
# then re-create the monitor (disable + enable), unless idle is off or Stay
# Awake is on (enable would clear Stay Awake).
python3 - <<'EDIT'
from pathlib import Path
p = Path("/usr/local/bin/idle-power-profile")
s = p.read_text()
s = s.replace('''print(f"idle: screensaver={ss} lock={lock}")
PY
}''', '''print(f"idle: screensaver={ss} lock={lock}")
sys.exit(10)
PY
  [[ $? -eq 10 ]] && rearm "$ss" "$lock"
}''')
s = s.replace('''apply() {''', '''status() { omarchy-shell idle status 2>/dev/null; }

field() { python3 -c "import json,sys; print(json.loads(sys.stdin.read() or '{}').get('$1'))"; }

rearm() {
  local want="$1/$2" i st
  for ((i = 0; i < 100; i++)); do
    st=$(status)
    [[ $(field screensaver <<<"$st")/$(field lock <<<"$st") == "$want" ]] && break
    sleep 0.1
  done
  st=$(status)
  [[ $(field enabled <<<"$st") == True && $(field stayAwake <<<"$st") == False ]] || return 0
  omarchy-shell idle disable
  omarchy-shell idle enable
  echo "idle monitor re-armed"
}

apply() {''')
p.write_text(s)
EDIT
grep -q 'rearm "$ss"' /usr/local/bin/idle-power-profile
