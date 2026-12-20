#!/bin/bash
set -eu
here=$(dirname "$0")

# Keep the shell's stdout separate from the observer's status channel.
exec 3>&1
for ((attempt = 1; attempt <= 4; attempt++)); do
  status=$(python "$here/observe.py" "$@")
  if (( status == 0 || status == -2 || status == -15 )); then
    break
  fi
done

if (( status < 0 )); then
  status=$((128 - status))
fi
exit "$status"
