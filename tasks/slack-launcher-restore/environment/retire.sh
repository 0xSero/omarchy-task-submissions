#!/bin/bash
set -eu
root=${1:?supply a fixture root}
file="$root/.local/share/applications/slack.desktop"
saved="$file.before-omarchy"
state="$root/.local/state/omarchy/slack"
pending="$state/refresh-pending"

if [[ -f $file ]] && python /app/desktop.py "$file"; then
  if [[ -f $saved ]]; then
    cp -- "$saved" "$file"
  else
    rm -- "$file"
  fi
  python /app/index.py "$root"
fi
rm -f -- "$state/theme.json" "$state/enabled"
