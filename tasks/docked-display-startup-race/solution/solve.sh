#!/bin/bash
set -eu

cat > /app/config/hypr/scripts/disable-internal-on-external.sh <<'SH'
#!/bin/bash

# Use only the external monitor when one is plugged in at login.
#
# DRM reports the cable before Hyprland has activated the monitor, so wait for a
# usable external output before switching the laptop panel off.

GIVE_UP_AFTER=7 # seconds

external_active() {
  hyprctl monitors -j | python3 -c '
import json, sys

internal = ("eDP", "LVDS", "DSI")
sys.exit(not any(
    not m.get("disabled") and m["name"] != "FALLBACK" and not m["name"].startswith(internal)
    for m in json.load(sys.stdin)
))'
}

omarchy-hw-external-monitors || exit 0

while ((SECONDS < GIVE_UP_AFTER)); do
  if external_active; then
    exec omarchy-hyprland-monitor-internal off
  fi
  sleep 0.1
done
SH
chmod +x /app/config/hypr/scripts/disable-internal-on-external.sh

# autostart.lua already starts the script, so drop the duplicate from the old format.
sed -i '/disable-internal-on-external\.sh/d' /app/config/hypr/autostart.conf
