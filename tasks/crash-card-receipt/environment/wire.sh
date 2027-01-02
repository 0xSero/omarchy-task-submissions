#!/bin/bash
# One persistent watcher. Only the helpers talk to the simulated desktop.
set -u
exec 3>&1 4<&0
request() {
  local code answer IFS=$'\t'
  printf '%s\n' "$*" >&3
  IFS=$'\t' read -r code answer <&4 || exit 1
  if [[ -n $answer ]]; then printf '%s\n' "$answer"; fi
  return "$code"
}
omarchy-notification-send() {
  local mode=quiet
  if [[ $1 == -p ]]; then mode=print; shift; fi
  request send "$mode" "$@"
}
omarchy-shell() { request ipc "$@"; }

source ./watch.sh
while IFS=$'\t' read -r now stamp kind app detail <&4; do
  observe "$now" "$stamp" "$kind" "$app" "$detail"
  printf 'done\n' >&3
done
