#!/bin/bash
set -euo pipefail

cat <<'EOF' >/app/omarchy/bin/omarchy-network-captive-portal
#!/bin/bash

# omarchy:summary=Open a captive portal's sign-in window, pausing any Tailscale exit node until online
# omarchy:group=network
# omarchy:args=<url>

set -euo pipefail

url=${1:?Usage: omarchy-network-captive-portal <url>}
tailscale_socket=/var/run/tailscale/tailscaled.sock
lock=${XDG_RUNTIME_DIR:-/run/user/$UID}/omarchy-network-captive-portal.lock
paused_exit_node=0

exit_node_active() {
  omarchy-cmd-present tailscale && tailscale status --json 2>/dev/null | jq -e '.ExitNodeStatus != null' >/dev/null
}

set_exit_node_enabled() {
  curl -fsS --unix-socket "$tailscale_socket" -X POST \
    "http://local-tailscaled.sock/localapi/v0/set-use-exit-node-enabled?enabled=$1" >/dev/null
}

restore_exit_node() {
  if (( paused_exit_node )); then
    paused_exit_node=0
    if set_exit_node_enabled true; then
      omarchy-notification-send -g "tailscale" "$(omarchy-i18n tailscale.exitNodeRestored)" 9>&-
    else
      omarchy-notification-send -g "tailscale" -u critical "$(omarchy-i18n tailscale.exitNodeRestoreFailed)" "$(omarchy-i18n tailscale.exitNodeRestoreHint)" 9>&-
    fi
  fi
}

launcher=0

open_portal_window() {
  omarchy-launch-webapp "$url" 9>&- >/dev/null 2>&1 &
  launcher=$!
}

portal_window_failed() {
  if (( launcher )) && ! kill -0 "$launcher" 2>/dev/null; then
    local status=0
    wait "$launcher" || status=$?
    launcher=0
    (( status != 0 ))
  else
    false
  fi
}

close_portal_window() {
  local host=${url#*://}
  host=${host%%/*}
  local class="^chrome-${host//./[.]}__.*$"
  local seen=0

  for (( i = 0; i < 20; i++ )); do
    if hyprctl clients -j | jq -e --arg class "$class" 'any(.[]; .class | test($class))' >/dev/null; then
      seen=1
      hyprctl dispatch "hl.dsp.window.close({ window = \"class:$class\" })" >/dev/null
    elif (( seen )); then
      break
    fi
    sleep 0.3
  done
}

wait_until_online() {
  local fast_until=$(( SECONDS + 300 ))

  until [[ $(LC_ALL=C timeout 5 nmcli networking connectivity check 2>/dev/null) == "full" ]]; do
    if portal_window_failed; then
      exit 1
    fi
    if (( SECONDS < fast_until )); then
      sleep 2
    else
      sleep 15
    fi
  done
}

mkdir -p "${lock%/*}"
exec 9>"$lock"
if flock -n 9; then
  trap restore_exit_node EXIT
  trap 'exit 143' INT TERM

  if exit_node_active && set_exit_node_enabled false; then
    paused_exit_node=1
    omarchy-notification-send -g "tailscale" "$(omarchy-i18n tailscale.exitNodePaused)" "$(omarchy-i18n tailscale.exitNodePausedForSignIn)" 9>&-
  fi

  open_portal_window
  wait_until_online
  close_portal_window
else
  open_portal_window
fi
EOF

cat <<'EOF' >/app/omarchy/migrations/1792507034.sh
#!/bin/bash
set -euo pipefail
echo "Check network connectivity against ping.omacom.io"

as_root() {
  if (( EUID == 0 )); then
    "$@"
  else
    sudo "$@"
  fi
}

if systemctl is-active --quiet NetworkManager; then
  as_root nmcli general reload conf
fi
EOF

chmod 0755 /app/omarchy/bin/omarchy-network-captive-portal /app/omarchy/migrations/1792507034.sh
bash -n /app/omarchy/bin/omarchy-network-captive-portal
bash -n /app/omarchy/migrations/1792507034.sh
