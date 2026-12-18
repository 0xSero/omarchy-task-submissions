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

profile_open() {
  local dir="$1"
  [[ -L "$dir/SingletonLock" || -e "$dir/SingletonLock" || -L "$dir/SingletonSocket" || -S "$dir/SingletonSocket" ]]
}

any_browser_open() {
  local dir
  for dir in "${BROWSER_DIRS[@]}"; do
    [[ -d "$dir" ]] || continue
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

while any_browser_open; do
  if ! omarchy-confirm "Close the browser windows to repair the Copy URL shortcut, then continue"; then
    echo "Skipped Copy URL shortcut repair while browser is open." >&2
    exit 0
  fi
done

for dir in "${BROWSER_DIRS[@]}"; do
  [[ -d "$dir" ]] || continue
  for prefs in $(find "$dir" -maxdepth 2 -name Preferences -type f 2>/dev/null); do
    repair_preferences "$prefs"
  done
done
