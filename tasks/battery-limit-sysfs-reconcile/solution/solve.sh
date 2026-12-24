#!/bin/bash
set -euo pipefail

cat > /app/bin/omarchy-battery-limit <<'EOF'
#!/bin/bash

# omarchy:summary=Manage the battery charge limit (80% cap, 100% once, or full)
# omarchy:subcommand=status [--shell] — Show the current battery charge limit state
# omarchy:subcommand=on — Enable the hardware battery charge limit
# omarchy:subcommand=off — Disable the charge limit and allow full charging
# omarchy:subcommand=once — Charge to 100% once, then re-enable the limit automatically
# omarchy:subcommand=toggle — Toggle the battery charge limit on or off

set -euo pipefail

state_dir="${OMARCHY_BATTERY_STATE_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/omarchy/battery}"
once_file="$state_dir/top-up-once"
power_supply_path="${OMARCHY_POWER_SUPPLY_PATH:-/sys/class/power_supply}"

usage() {
  echo "Usage: omarchy-battery-limit [status [--shell]|on|off|once|toggle]" >&2
  exit 2
}

action="${1:-status}"
shell_output=false
if [[ $action == "status" && ${2:-} == "--shell" ]]; then
  shell_output=true
elif (( $# > 1 )); then
  usage
fi

upower_prop() {
  local path=$1 prop=$2 raw
  raw=$(busctl get-property org.freedesktop.UPower "$path" org.freedesktop.UPower.Device "$prop" 2>/dev/null) || return 1
  raw=${raw#* }
  raw=${raw#\"}
  raw=${raw%\"}
  printf '%s\n' "$raw"
}

mapfile -t battery_paths < <(
  busctl --no-pager tree --list org.freedesktop.UPower 2>/dev/null | grep '/org/freedesktop/UPower/devices/battery_' || true
)

supported_batteries=()
for path in "${battery_paths[@]}"; do
  [[ -n $path ]] || continue
  [[ $(upower_prop "$path" PowerSupply || true) == "true" ]] || continue
  [[ $(upower_prop "$path" ChargeThresholdSupported || true) == "true" ]] || continue
  supported_batteries+=("$path")
done

threshold_enabled() {
  local path=$1 native end_file sysfs_end
  native=$(upower_prop "$path" NativePath || true)
  end_file=$power_supply_path/$native/charge_control_end_threshold

  if [[ -n $native && -r $end_file ]]; then
    sysfs_end=$(<"$end_file")
    if [[ $sysfs_end =~ ^[0-9]+$ ]] && (( sysfs_end > 0 && sysfs_end < 100 )); then
      printf 'true\n'
    else
      printf 'false\n'
    fi
  else
    upower_prop "$path" ChargeThresholdEnabled
  fi
}

effective_state() {
  if (( ${#supported_batteries[@]} == 0 )); then
    printf 'unsupported\n'
    return 0
  fi

  local enabled_count=0 path
  for path in "${supported_batteries[@]}"; do
    if [[ $(threshold_enabled "$path") == "true" ]]; then
      (( ++enabled_count ))
    fi
  done

  if (( enabled_count == ${#supported_batteries[@]} )); then
    printf 'on\n'
  elif (( enabled_count > 0 )); then
    printf 'mixed\n'
  elif [[ -f $once_file ]]; then
    printf 'once\n'
  else
    printf 'off\n'
  fi
}

apply_threshold() {
  local want=$1 path actual
  if (( ${#supported_batteries[@]} == 0 )); then
    echo "Battery charge limit is not supported on this machine." >&2
    exit 1
  fi

  for path in "${supported_batteries[@]}"; do
    busctl call org.freedesktop.UPower "$path" org.freedesktop.UPower.Device EnableChargeThreshold b "$want" >/dev/null
    actual=$(threshold_enabled "$path") || actual=""
    if [[ $actual != "$want" ]]; then
      echo "Charge threshold ($want) did not take effect on $path." >&2
      exit 1
    fi
  done
}

notify_shell() {
  omarchy-shell -q battery refreshChargeLimit >/dev/null 2>&1 || true
}

case "$action" in
  status)
    cur=$(effective_state)
    if [[ $shell_output == "true" ]]; then
      printf 'state\t%s\n' "$cur"
      if (( ${#supported_batteries[@]} > 0 )); then
        first=${supported_batteries[0]}
        settings_mask=$(upower_prop "$first" ChargeThresholdSettingsSupported || echo "0")
        end_val=$(upower_prop "$first" ChargeEndThreshold || true)
        start_val=$(upower_prop "$first" ChargeStartThreshold || true)
        printf 'supported\t1\n'
        if (( settings_mask == 4 )); then
          printf 'mode\tfirmware\n'
        else
          printf 'mode\tthreshold\n'
        fi
        if [[ -n $end_val ]]; then
          printf 'end\t%s\n' "$end_val"
        fi
        if [[ -n $start_val ]]; then
          printf 'start\t%s\n' "$start_val"
        fi
      else
        printf 'supported\t0\n'
      fi
    else
      printf '%s\n' "$cur"
    fi
    ;;
  on)
    apply_threshold true
    rm -f "$once_file"
    notify_shell
    ;;
  off)
    apply_threshold false
    rm -f "$once_file"
    notify_shell
    ;;
  once)
    apply_threshold false
    mkdir -p "$state_dir"
    printf '%s\n' "$(date +%s)" >"$once_file"
    notify_shell
    ;;
  toggle)
    cur=$(effective_state)
    if [[ $cur == "on" || $cur == "once" ]]; then
      apply_threshold false
      rm -f "$once_file"
    else
      apply_threshold true
      rm -f "$once_file"
    fi
    notify_shell
    ;;
  *)
    usage
    ;;
esac
EOF

cat > /app/bin/omarchy-battery-status <<'EOF'
#!/bin/bash

# omarchy:summary=Returns battery status and charge limit fields for the shell power panel.
# omarchy:args=[--shell]

set -euo pipefail

shell_output=false
power_supply_path="${OMARCHY_POWER_SUPPLY_PATH:-/sys/class/power_supply}"
battery_state_dir="${OMARCHY_BATTERY_STATE_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/omarchy/battery}"

case "${1:-}" in
  "")
    ;;
  --shell)
    shell_output=true
    ;;
  *)
    echo "Usage: omarchy-battery-status [--shell]" >&2
    exit 2
    ;;
esac

read_sysfs_number() {
  local value
  { value=$(<"$1"); } 2>/dev/null || return 1
  [[ $value =~ ^-?[0-9]+$ ]] || return 1
  echo "$value"
}

battery=""
battery_info=""
while read -r candidate; do
  [[ -n $candidate ]] || continue
  candidate_info=$(upower -i "$candidate" 2>/dev/null) || continue
  if grep -qE '^\s*power supply:\s+yes' <<<"$candidate_info"; then
    battery=$candidate
    battery_info=$candidate_info
    break
  fi
done < <(upower -e 2>/dev/null | grep '/battery_' || true)
[[ -z $battery ]] && exit 0

percentage=$(awk '/percentage:/ { gsub(/%/, "", $2); print int($2); exit }' <<<"$battery_info")
state=$(awk '/state:/ { print $2; exit }' <<<"$battery_info")
native_path=$(awk '/native-path:/ { print $2; exit }' <<<"$battery_info")
battery_path="$power_supply_path/$native_path"

upower_threshold_start=$(awk '/charge-start-threshold:/ { gsub(/%/, "", $2); print int($2); exit }' <<<"$battery_info")
upower_threshold_end=$(awk '/charge-end-threshold:/ { gsub(/%/, "", $2); print int($2); exit }' <<<"$battery_info")
upower_threshold_enabled=$(awk '/charge-threshold-enabled:/ { print tolower($2); exit }' <<<"$battery_info")
upower_threshold_supported=$(awk '/charge-threshold-supported:/ { print tolower($2); exit }' <<<"$battery_info")

sysfs_threshold_end=$(read_sysfs_number "$battery_path/charge_control_end_threshold" || true)
sysfs_threshold_start=$(read_sysfs_number "$battery_path/charge_control_start_threshold" || true)

threshold_start=""
threshold_end=""
if [[ -n $sysfs_threshold_end ]]; then
  if (( sysfs_threshold_end > 0 && sysfs_threshold_end < 100 )); then
    threshold_end=$sysfs_threshold_end
    if [[ -n $sysfs_threshold_start ]] && (( sysfs_threshold_start > 0 && sysfs_threshold_start < threshold_end )); then
      threshold_start=$sysfs_threshold_start
    fi
  fi
elif [[ $upower_threshold_enabled != "no" ]]; then
  if [[ -n $upower_threshold_end ]] && (( upower_threshold_end > 0 && upower_threshold_end < 100 )); then
    threshold_end=$upower_threshold_end
    threshold_start=$upower_threshold_start
  fi
fi

if [[ $shell_output == "true" ]]; then
  printf 'percentage\t%s\n' "${percentage:-0}"
  printf 'state\t%s\n' "${state:-unknown}"
  printf 'native_path\t%s\n' "${native_path:-}"

  if [[ $upower_threshold_supported == "yes" ]]; then
    limit_mode="threshold"
    if command -v busctl >/dev/null 2>&1; then
      settings_mask=$(busctl get-property org.freedesktop.UPower "$battery" org.freedesktop.UPower.Device ChargeThresholdSettingsSupported 2>/dev/null | awk '{ print $2 }' || echo "0")
      if [[ $settings_mask == "4" ]]; then
        limit_mode="firmware"
      fi
    fi

    limit_state="off"
    if [[ -z $sysfs_threshold_end && $upower_threshold_enabled == "yes" ]] || { [[ -n $threshold_end ]] && (( threshold_end < 100 )); }; then
      limit_state="on"
    elif [[ $limit_mode == "firmware" ]] && command -v busctl >/dev/null 2>&1; then
      if [[ $(busctl get-property org.freedesktop.UPower "$battery" org.freedesktop.UPower.Device ChargeThresholdEnabled 2>/dev/null || true) == "b true" ]]; then
        limit_state="on"
      elif [[ -f $battery_state_dir/top-up-once ]]; then
        limit_state="once"
      fi
    elif [[ -f $battery_state_dir/top-up-once ]]; then
      limit_state="once"
    fi

    limit_end=$upower_threshold_end
    [[ -n $limit_end ]] || limit_end=$threshold_end
    if [[ -z $limit_end && $limit_mode == "threshold" ]]; then
      limit_end=80
    fi

    printf 'limit_state\t%s\n' "$limit_state"
    printf 'limit_mode\t%s\n' "$limit_mode"
    [[ -n $limit_end ]] && printf 'limit_end\t%s\n' "$limit_end"
    [[ -n $upower_threshold_start ]] && printf 'limit_start\t%s\n' "$upower_threshold_start"
  fi
  exit 0
fi

if [[ -n $threshold_end ]]; then
  printf '%s%%  ·  Holding at %s%%\n' "${percentage:-0}" "$threshold_end"
else
  printf '%s%%\n' "${percentage:-0}"
fi
EOF

chmod +x /app/bin/omarchy-battery-limit /app/bin/omarchy-battery-status
