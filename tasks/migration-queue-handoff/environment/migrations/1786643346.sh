#!/bin/bash
# Repair Copy URL in profiles that still point to the retired extension.
roots=("$HOME/.config/chromium" "$HOME/.config/google-chrome"
       "$HOME/.config/BraveSoftware/Brave-Browser")

pending=()
for root in "${roots[@]}"; do
  for pref in "$root"/*/Preferences; do
    [[ -f $pref ]] || continue
    if copy-url-prefs needs "$pref"; then
      pending+=("$pref")
    fi
  done
done

for root in "${roots[@]}"; do
  if [[ -e $root/SingletonLock ]]; then
    gum confirm "Close the browser windows, then continue" 2>/dev/null || exit 1
  fi
done

for pref in "${pending[@]}"; do
  copy-url-prefs repair "$pref"
done
