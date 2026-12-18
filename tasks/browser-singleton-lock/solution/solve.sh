#!/bin/bash
set -euo pipefail

cat <<'EOF' >/app/omarchy/migrations/1786643346.sh
#!/bin/bash
# Migration 1786643346: Repair the Copy URL shortcut for Chromium-family
# profiles that predate its pinned extension ID.

set -euo pipefail

PINNED_EXTENSION_ID="fngmhnnpilhplaeedifhccceomclgfbg"
COPY_URL_COMMAND="copy-url"

BROWSER_DIRS=(
  "$HOME/.config/chromium"
  "$HOME/.config/google-chrome"
  "$HOME/.config/BraveSoftware/Brave-Browser"
  "$HOME/.config/vivaldi"
  "$HOME/.config/microsoft-edge"
  "$HOME/.config/opera"
  "$HOME/.config/helium"
)

current_hostname() {
  if [[ -n ${OMARCHY_HOSTNAME:-} ]]; then
    printf '%s\n' "$OMARCHY_HOSTNAME"
  else
    hostname
  fi
}

is_chromium_browser_pid() {
  local pid="$1"
  local stat_line after_comm state comm

  [[ -d "/proc/$pid" ]] || return 1
  stat_line=$(cat "/proc/$pid/stat" 2>/dev/null) || return 1
  after_comm="${stat_line##*) }"
  state="${after_comm%% *}"
  case "$state" in
    Z|X|x) return 1 ;;
  esac

  comm=$(cat "/proc/$pid/comm" 2>/dev/null) || return 1
  case "$comm" in
    chromium|chromium-browser|chrome|google-chrome*|brave|brave-browser|vivaldi|vivaldi-bin|msedge|microsoft-edge*|opera|helium)
      return 0
      ;;
  esac
  return 1
}

socket_listening() {
  local sock="$1"
  python3 -c '
import socket, sys
s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
s.settimeout(0.2)
try:
    s.connect(sys.argv[1])
    sys.exit(0)
except OSError:
    sys.exit(1)
finally:
    s.close()
' "$sock" 2>/dev/null
}

profile_open() {
  local dir="$1"
  local lock="$dir/SingletonLock"
  local sock="$dir/SingletonSocket"
  local target lock_host lock_pid local_host

  if [[ -L "$lock" ]]; then
    target=$(readlink "$lock" 2>/dev/null || true)
    if [[ -z $target || $target != *-* ]]; then
      return 0
    fi
    lock_host="${target%-*}"
    lock_pid="${target##*-}"
    if [[ -z $lock_host || ! $lock_pid =~ ^[1-9][0-9]*$ ]]; then
      return 0
    fi

    local_host=$(current_hostname)
    if [[ $lock_host != "$local_host" ]]; then
      return 0
    fi

    if is_chromium_browser_pid "$lock_pid"; then
      return 0
    fi
    return 1
  elif [[ -e "$lock" ]]; then
    return 0
  fi

  if [[ -S "$sock" || -L "$sock" ]]; then
    if socket_listening "$sock"; then
      return 0
    fi
  fi

  return 1
}

profile_needs_repair() {
  local prefs="$1"
  jq -e --arg id "$PINNED_EXTENSION_ID" --arg cmd "$COPY_URL_COMMAND" '
    (.extensions.commands | type) == "object"
    and any(.extensions.commands[]; (. | type) == "object" and .command_name == $cmd and .extension != $id)
  ' "$prefs" >/dev/null 2>&1
}

browser_needs_repair() {
  local dir="$1"
  local prefs
  while IFS= read -r -d '' prefs; do
    if profile_needs_repair "$prefs"; then
      return 0
    fi
  done < <(find "$dir" -maxdepth 2 -name Preferences -type f -print0 2>/dev/null)
  return 1
}

any_affected_browser_open() {
  local dir
  for dir in "${AFFECTED_DIRS[@]}"; do
    if profile_open "$dir"; then
      return 0
    fi
  done
  return 1
}

repair_preferences() {
  local prefs="$1"
  local tmp
  tmp=$(mktemp)
  if jq --arg id "$PINNED_EXTENSION_ID" --arg cmd "$COPY_URL_COMMAND" '
    if (.extensions.commands | type) == "object" then
      .extensions.commands |= with_entries(
        if (.value | type) == "object"
           and .value.command_name == $cmd
           and .value.extension != $id then
          .value.extension = $id
        else
          .
        end
      )
    else
      .
    end
  ' "$prefs" >"$tmp"; then
    mv "$tmp" "$prefs"
  else
    rm -f "$tmp"
    return 1
  fi
}

AFFECTED_DIRS=()
for dir in "${BROWSER_DIRS[@]}"; do
  [[ -d "$dir" ]] || continue
  if browser_needs_repair "$dir"; then
    AFFECTED_DIRS+=("$dir")
  fi
done

(( ${#AFFECTED_DIRS[@]} > 0 )) || exit 0

while any_affected_browser_open; do
  if ! omarchy-confirm "Close the browser windows to repair the Copy URL shortcut, then continue"; then
    echo "Aborted Copy URL shortcut repair while browser is open." >&2
    exit 1
  fi
done

for dir in "${AFFECTED_DIRS[@]}"; do
  while IFS= read -r -d '' prefs; do
    if profile_needs_repair "$prefs"; then
      repair_preferences "$prefs"
    fi
  done < <(find "$dir" -maxdepth 2 -name Preferences -type f -print0 2>/dev/null)
done
EOF

chmod 0755 /app/omarchy/migrations/1786643346.sh
bash -n /app/omarchy/migrations/1786643346.sh
