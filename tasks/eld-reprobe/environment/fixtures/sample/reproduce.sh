#!/bin/bash
set -euo pipefail
state=$(mktemp -d)
trap 'rm -rf "$state"' EXIT
printf '{"sound:HDMI0":"old","sound:HDMI1":"keep","usb:HDMI0":"USB"}\n' > "$state/labels.json"
export OMARCHY_RESTART_LOG="$state/restarts.log"
export OMARCHY_RESTART_EXIT=0
out=$(/app/bin/omarchy-eld-sync "$state" /app/fixtures/sample/snapshot)
echo "status: $out"
echo "labels.json: $(cat "$state/labels.json")"
echo "restarts: $(cat "$state/restarts.log" 2>/dev/null || echo none)"
