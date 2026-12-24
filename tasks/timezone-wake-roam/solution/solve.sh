#!/bin/bash
set -eu
cat > /app/bin/omarchy-network-suggest-timezone <<'SCRIPT'
#!/bin/bash
set -euo pipefail
export LC_ALL=C

connection() {
  local host route dev='' link uuid
  for host in 1.1.1.1 2606:4700:4700::1111; do
    route=$(ip route get "$host" 2>/dev/null) || continue
    [[ $route =~ (^|[[:space:]])dev[[:space:]]+([^[:space:]]+) ]] || return 1
    local found=${BASH_REMATCH[2]}
    [[ -z $dev || $dev == "$found" ]] || return 1
    dev=$found
  done
  [[ -n $dev ]] || return 1
  link=$(nmcli -g GENERAL.TYPE,GENERAL.CON-UUID device show "$dev" 2>/dev/null) || return 1
  uuid=${link#*$'\n'}
  [[ $link == wifi$'\n'"$uuid" || $link == ethernet$'\n'"$uuid" ]] || return 1
  [[ $uuid =~ ^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$ ]] || return 1
  echo "$uuid"
}

current_zone() {
  timedatectl show -p Timezone --value
}

# Check again after a slow lookup or a delayed action. Never use POSIX TZ
# fallback semantics for unknown names.
still_relevant() {
  local zones
  [[ -n $to && $to != *$'\n'* ]] || return 1
  [[ $(connection) == "$uuid" && $(current_zone) == "$from" ]] || return 1
  zones=$(timedatectl list-timezones) || return 1
  [[ $'\n'$zones$'\n' == *$'\n'"$to"$'\n'* ]] || return 1
  here=$(TZ="$from" date -d "@$OMARCHY_EPOCH" +%H:%M) || return 1
  there=$(TZ="$to" date -d "@$OMARCHY_EPOCH" +%H:%M) || return 1
  [[ $here != "$there" ]]
}

uuid=$(connection) || exit 0
dir="$XDG_RUNTIME_DIR/omarchy-timezone/$uuid"
mkdir -p "$dir"
exec 9>"$dir/lock"
flock 9
from=$(current_zone) || exit 0

if (( $# )); then
  [[ $# == 5 && $1 == switch && $3 == "$uuid" && $4 == "$from" ]] || exit 0
  [[ -f $dir/offer ]] || exit 0
  read -r id source target < "$dir/offer"
  [[ $id == "$2" && $source == "$from" && $target == "$5" ]] || exit 0
  to=$target
  still_relevant || exit 0
  if omarchy-apply-timezone "$to"; then
    rm -f "$dir/offer"
    omarchy-clock-refresh || true
  fi
  exit 0
fi

# Reserve a generation before leaving the lock for the slow request.
generation=0
if [[ -f $dir/latest ]]; then read -r generation < "$dir/latest"; fi
generation=$((generation + 1))
echo "$generation" > "$dir/latest"
flock -u 9
to=$(omarchy-geo-timezone) || exit 0
flock 9
[[ $(<"$dir/latest") == "$generation" ]] || exit 0
still_relevant || exit 0
if [[ -f $dir/offer ]]; then
  read -r _ source target < "$dir/offer"
  [[ $source != "$from" || $target != "$to" ]] || exit 0
fi
if id=$(omarchy-timezone-offer "$uuid" "$from" "$to" "$here" "$there"); then
  printf '%s %s %s\n' "$id" "$from" "$to" > "$dir/offer"
fi
SCRIPT
chmod +x /app/bin/omarchy-network-suggest-timezone
