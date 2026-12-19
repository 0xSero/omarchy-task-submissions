#!/bin/bash
set -eu

# The fix proposed upstream: announce a received .desktop file like any other,
# but never wire the notification's click to open it.
python3 -I - /app/bin/omarchy-tailscale-receive <<'PY'
import sys

path = sys.argv[1]
with open(path, encoding="utf-8", newline="") as f:
    text = f.read()

old = '''  # Announcing is best-effort: the file is already delivered, and under `set -e`
  # a notification outage would otherwise kill the long-running receiver.
  omarchy-notification-send "${args[@]}" --exec xdg-open "$path" || true
'''
new = '''  # A .desktop file is an application launcher: on a desktop that honors it, a
  # single click to "open" runs its Exec line, and a Taildrop sender picks both
  # the name and the contents. Announce it, but never wire the click to dispatch
  # one -- the saved file is there for the user to inspect instead.
  #
  # Announcing is best-effort: the file is already delivered, and under `set -e`
  # a notification outage would otherwise kill the long-running receiver.
  if [[ ${name,,} == *.desktop ]]; then
    omarchy-notification-send "${args[@]}" || true
  else
    omarchy-notification-send "${args[@]}" --exec xdg-open "$path" || true
  fi
'''
if text.count(old) != 1:
    sys.exit("expected one match for the announcement")
text = text.replace(old, new)

with open(path, "w", encoding="utf-8", newline="") as f:
    f.write(text)
PY
