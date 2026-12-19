#!/bin/bash
set -euo pipefail

cat <<'EOF' >/app/omarchy/bin/omarchy-brightness-keyboard
#!/bin/bash

# omarchy:summary=Adjust keyboard backlight brightness using available steps.
# omarchy:args=[--no-osd] <up|down|cycle|off|restore>

no_osd=0
if [[ ${1:-} == "--no-osd" ]]; then
  no_osd=1
  shift
fi

direction="${1:-up}"
leds_path="${OMARCHY_LEDS_PATH:-/sys/class/leds}"

# Find keyboard backlight device (look for *kbd_backlight* pattern in leds class).
device=""
for candidate in "$leds_path"/*kbd_backlight*; do
  if [[ -e $candidate ]]; then
    device="$(basename "$candidate")"
    break
  fi
done

if [[ -z $device ]]; then
  echo "No keyboard backlight device found" >&2
  exit 1
fi

state_name="omarchy-keyboard-backlight-$device"
state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/omarchy"
if ! mkdir -p "$state_dir" 2>/dev/null || [[ ! -w $state_dir ]]; then
  if [[ -n ${XDG_RUNTIME_DIR:-} && -d $XDG_RUNTIME_DIR && -w $XDG_RUNTIME_DIR ]]; then
    state_dir="$XDG_RUNTIME_DIR"
  else
    echo "No writable user state directory for keyboard brightness." >&2
    exit 1
  fi
fi
state_file="$state_dir/$state_name"

exec {lock_fd}>"$state_file.lock" || exit 1
flock "$lock_fd" || exit 1

if [[ -n ${XDG_RUNTIME_DIR:-} && -d $XDG_RUNTIME_DIR && $state_dir != "$XDG_RUNTIME_DIR" ]]; then
  runtime_file="$XDG_RUNTIME_DIR/$state_name"
  runtime_lock="$runtime_file.lock"
  runtime_locked=0
  if { [[ -f $runtime_lock ]] && exec {runtime_lock_fd}<"$runtime_lock"; } 2>/dev/null ||
    { exec {runtime_lock_fd}>"$runtime_lock"; } 2>/dev/null; then
    if flock "$runtime_lock_fd"; then
      runtime_locked=1
    fi
  fi
  if (( runtime_locked )); then
    if [[ -f $runtime_file && ( ! -f $state_file || $runtime_file -nt $state_file ) ]]; then
      state_file="$runtime_file"
    fi
  elif [[ -f $runtime_file && ( ! -f $state_file || $runtime_file -nt $state_file ) ]] &&
    [[ $direction == "off" || $direction == "restore" ]]; then
    echo "Could not lock a newer keyboard brightness choice; leaving the light unchanged." >&2
    exit 1
  fi
fi

save_brightness() {
  if printf '%s\n' "$1" >"$state_file.tmp" && mv -T -- "$state_file.tmp" "$state_file"; then
    return 0
  else
    rm -f -- "$state_file.tmp"
    return 1
  fi
}

if [[ $direction == "off" ]]; then
  current_brightness="$(brightnessctl -d "$device" get)" || exit 1

  if (( current_brightness > 0 )); then
    if ! save_brightness "$current_brightness"; then
      if ! { read -r saved_brightness <"$state_file" && [[ $saved_brightness =~ ^[0-9]+$ ]] && (( saved_brightness == current_brightness )); }; then
        echo "Could not save keyboard brightness; leaving the light on to preserve its level." >&2
        exit 1
      fi
    fi
    brightnessctl -d "$device" set 0 >/dev/null || exit 1
  fi
  exit 0
elif [[ $direction == "restore" ]]; then
  if [[ -f $state_file ]]; then
    read -r saved_brightness <"$state_file" || exit 1
    [[ $saved_brightness =~ ^[0-9]+$ ]] || exit 1
    current_brightness=$(brightnessctl -d "$device" get) || exit 1
    if (( saved_brightness != current_brightness )); then
      brightnessctl -d "$device" set "$saved_brightness" >/dev/null || exit 1
    fi
  fi
  exit 0
fi

max_brightness="$(brightnessctl -d "$device" max)" || exit 1
current_brightness="$(brightnessctl -d "$device" get)" || exit 1

step=$(( max_brightness / 10 ))
(( step < 1 )) && step=1

if [[ $direction == "cycle" ]]; then
  new_brightness=$(( current_brightness + step ))
  (( new_brightness > max_brightness )) && new_brightness=0
elif [[ $direction == "up" ]]; then
  new_brightness=$(( current_brightness + step ))
  (( new_brightness > max_brightness )) && new_brightness=$max_brightness
else
  new_brightness=$(( current_brightness - step ))
  (( new_brightness < 0 )) && new_brightness=0
fi

brightnessctl -d "$device" set "$new_brightness" >/dev/null || exit 1
if ! save_brightness "$new_brightness"; then
  if (( current_brightness > 0 )); then
    brightnessctl -d "$device" set "$current_brightness" >/dev/null || true
  fi
  echo "Could not save keyboard brightness; the adjustment was not recorded." >&2
  exit 1
fi
(( no_osd )) || omarchy-osd -i keyboard -p "$(( new_brightness * 100 / max_brightness ))"
EOF

chmod 0755 /app/omarchy/bin/omarchy-brightness-keyboard
bash -n /app/omarchy/bin/omarchy-brightness-keyboard
