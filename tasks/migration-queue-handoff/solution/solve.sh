#!/bin/bash
set -eu
cd /app

cat > bin/omarchy-migrate <<'RUNNER'
#!/bin/bash
set -euo pipefail
export LC_ALL=C
state=${OMARCHY_MIGRATION_STATE:-$HOME/.local/state/omarchy/migrations}
case ${1:-} in
  --pending|--check) query=1 ;;
  '') query=0 ;;
  *) exit 2 ;;
esac

# Expand the file list before running the first child. No queue descriptor
# is needed, and both a terminal and a pipe retain their original meaning.
empty=1
for path in "$OMARCHY_PATH"/migrations/*.sh; do
  name=${path##*/}
  [[ -f $path && ! -f $state/$name ]] || continue
  if (( query )); then
    printf '%s\n' "$name"
    empty=0
    continue
  fi

  mkdir -p "$state"
  echo "Running migration $name"
  status=0
  bash -euo pipefail "$path" || status=$?
  case $status in
    0) touch "$state/$name" ;;
    75) echo "Deferred $name until its package arrives"; exit 0 ;;
    *) exit "$status" ;;
  esac
done

if (( query )); then
  exit "$empty"
fi
omarchy-notification-dismiss "Omarchy Migrations" || true
RUNNER

cat > migrations/1786643346.sh <<'REPAIR'
#!/bin/bash
roots=("$HOME/.config/chromium" "$HOME/.config/google-chrome"
       "$HOME/.config/BraveSoftware/Brave-Browser")

is_open() {
  local root=$1
  [[ -L $root/SingletonLock || -e $root/SingletonLock || -S $root/SingletonSocket ]]
}

scan() {
  local root profile pref affected
  pending=()
  blocked=0
  for root in "${roots[@]}"; do
    affected=0
    for profile in "$root"/*; do
      [[ -d $profile ]] || continue
      pref=$profile/Preferences
      if [[ -f $pref ]] && copy-url-prefs needs "$pref"; then
        pending+=("$pref")
        affected=1
      elif [[ -f $pref.omarchy-copy-url-repair.bak ]]; then
        affected=1
      fi
    done
    if (( affected )) && is_open "$root"; then
      blocked=1
    fi
  done
}

scan
while (( blocked )); do
  gum confirm "Close the affected browser windows, then continue" || exit 1
  scan
done
for pref in "${pending[@]}"; do
  # A browser can finish writing another profile while the previous edit runs.
  [[ -f $pref ]] || continue
  if copy-url-prefs needs "$pref"; then
    if is_open "${pref%/*/*}"; then exit 1; fi
    copy-url-prefs repair "$pref"
  fi
done

# The browser may have started and exited entirely inside the write window.
scan
(( blocked == 0 && ${#pending[@]} == 0 )) || exit 1
REPAIR
chmod +x bin/omarchy-migrate
