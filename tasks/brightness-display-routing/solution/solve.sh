#!/bin/bash
set -eu

cat > /app/bin/omarchy-brightness-display <<'SH'
#!/bin/bash
set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PATH="$SCRIPT_DIR:$PATH"

no_osd=0
monitor=""

while (( $# > 0 )); do
  case "$1" in
  --no-osd)
    no_osd=1
    shift
    ;;
  --monitor)
    (( $# >= 2 )) || exit 1
    monitor="$2"
    shift 2
    ;;
  *)
    break
    ;;
  esac
done

parse_brightnessctl_percent() {
  local line="${1%%$'\n'*}" pct
  IFS=, read -r _ _ _ pct _ <<<"$line"
  pct=${pct%\%}
  [[ $pct =~ ^[0-9]+$ ]] || return 1
  printf '%s\n' "$pct"
}

backlight_brightness() {
  local out
  out=$(brightnessctl -d "$1" -m 2>/dev/null) || return 1
  parse_brightnessctl_percent "$out"
}

[[ -n $monitor ]] || monitor="$(omarchy-hyprland-monitor-focused 2>/dev/null || true)"

monitor_is_internal() {
  [[ $monitor =~ ^(eDP|LVDS|DSI)- ]]
}

use_apple_display() {
  ! monitor_is_internal && omarchy-hyprland-monitor-focused-apple "$monitor" 2>/dev/null
}

monitor_may_have_ddc() {
  local displays_conf="${DISPLAYS_CONF:-/usr/share/omarchy-platform/displays.conf}"
  local drm_root="${DRM_ROOT:-/sys/class/drm}"
  local directive="" argument=""
  [[ -r $displays_conf ]] || return 0

  while IFS=$' \t\r' read -r directive argument || [[ -n $directive ]]; do
    if [[ $directive == "ddc-require-connector-ddc" && -z $argument ]]; then
      compgen -G "$drm_root/card*-$monitor/ddc" >/dev/null
      return
    fi
  done <"$displays_conf"
  return 0
}

use_ddc_display() {
  [[ -n $monitor ]] && ! monitor_is_internal && monitor_may_have_ddc
}

use_backlight_display() {
  [[ -z $monitor ]] || monitor_is_internal
}

if (( $# == 0 )); then
  if use_apple_display; then
    omarchy-brightness-display-apple
    exit
  elif use_ddc_display; then
    omarchy-brightness-display-ddc "$monitor"
    exit
  elif ! use_backlight_display; then
    exit 1
  fi

  device="$(omarchy-hw-display)" || exit 1
  backlight_brightness "$device"
  exit
fi

step="$1"

exec {lock_fd}>"${XDG_RUNTIME_DIR:-/tmp}/omarchy-brightness-display.lock"
flock -n "$lock_fd" || exit 0

if use_apple_display; then
  if (( no_osd )); then
    omarchy-brightness-display-apple --no-osd "$step"
  else
    omarchy-brightness-display-apple "$step"
  fi
elif use_ddc_display; then
  brightness="$(omarchy-brightness-display-ddc "$monitor" "$step")" || exit 1
  (( no_osd )) || omarchy-osd -i brightness -p "$brightness"
elif ! use_backlight_display; then
  exit 1
else
  device="$(omarchy-hw-display)" || exit 1
  current=$(backlight_brightness "$device") || exit 1

  if [[ $step == "+5%" ]]; then
    if (( current < 5 )); then
      (( target = current + 1 ))
    else
      (( target = current + 5 ))
    fi
    (( target > 100 )) && target=100
    step="$target%"
  elif [[ $step == "5%-" ]]; then
    if (( current <= 5 )); then
      (( target = current - 1 ))
    else
      (( target = current - 5 ))
    fi
    (( target < 1 )) && target=1
    step="$target%"
  fi

  brightnessctl -d "$device" set "$step" >/dev/null
  (( no_osd )) || omarchy-osd -i brightness -p "$(backlight_brightness "$device")"
fi
SH

cat > /app/bin/omarchy-brightness-display-ddc <<'SH'
#!/bin/bash
set -u

monitor="${1:-}"
step="${2:-}"

[[ -n $monitor ]] || exit 1

cache_dir="${XDG_RUNTIME_DIR:-/tmp}/omarchy-brightness-display-ddc"
cache_name="${monitor//[^[:alnum:]_.-]/_}"
cache_file="$cache_dir/$cache_name.bus"
unavailable_cache_seconds=60
range_cache_seconds=10

cache_unavailable() {
  mkdir -p "$cache_dir" 2>/dev/null || true
  printf 'unavailable %s\n' "$(date +%s)" >"$cache_file" 2>/dev/null || true
}

detect_bus() {
  ddcutil --skip-ddc-checks detect --brief 2>/dev/null | awk -v monitor="$monitor" '
    /I2C bus:/ {
      bus = $NF
      sub(/^.*\/i2c-/, "", bus)
    }

    /DRM connector:/ {
      connector = $NF
      sub(/^card[0-9]+-/, "", connector)
      if (connector == monitor && bus != "") {
        print bus
        exit
      }
      bus = ""
    }
  '
}

find_bus() {
  local bus=""
  local cached_value=""
  local now=0

  if [[ -r $cache_file ]]; then
    read -r bus cached_value _ <"$cache_file" || true
  fi

  if [[ $bus == "unavailable" ]]; then
    now=$(date +%s)
    if [[ $cached_value =~ ^[0-9]+$ ]] && (( now - cached_value < unavailable_cache_seconds )); then
      return 1
    fi
    bus=""
    rm -f "$cache_file"
  fi

  if [[ -z $bus ]]; then
    bus="$(detect_bus)" || return 1
    if [[ ! $bus =~ ^[0-9]+$ ]]; then
      cache_unavailable
      return 1
    fi
    mkdir -p "$cache_dir" 2>/dev/null || true
    printf '%s\n' "$bus" >"$cache_file" 2>/dev/null || true
  fi

  printf '%s\n' "$bus"
}

read_vcp() {
  local bus="$1"

  ddcutil --bus "$bus" --skip-ddc-checks getvcp 10 --brief 2>/dev/null | awk '
    $1 == "VCP" && toupper($2) == "10" && $3 == "C" && $4 ~ /^[0-9]+$/ && $5 ~ /^[0-9]+$/ && $5 > 0 {
      print $4, $5
      found = 1
      exit
    }

    END { exit !found }
  '
}

read_brightness() {
  local bus=""
  local cached_bus=""
  local cached_maximum=""
  local now=0
  local values=""

  if [[ -r $cache_file ]]; then
    read -r cached_bus cached_maximum _ <"$cache_file" || true
  fi

  bus="$(find_bus)" || return 1
  values="$(read_vcp "$bus")" || {
    if [[ $cached_bus =~ ^[0-9]+$ && $cached_maximum =~ ^[0-9]+$ ]]; then
      rm -f "$cache_file"
    else
      cache_unavailable
    fi
    return 1
  }

  now=$(date +%s)
  mkdir -p "$cache_dir" 2>/dev/null || true
  printf '%s %s %s\n' "$bus" "${values##* }" "$now" >"$cache_file" 2>/dev/null || true
  printf '%s %s\n' "$bus" "$values"
}

bus=""
current=""
maximum=""
percent=""
range_cached_at=""

if [[ -z $step ]]; then
  read -r bus current maximum < <(read_brightness) || exit 1
  [[ -n ${bus:-} && -n ${current:-} && -n ${maximum:-} ]] || exit 1
  (( percent = (current * 100 + maximum / 2) / maximum ))
  printf '%s\n' "$percent"
  exit 0
fi

if [[ $step =~ ^([0-9]+)%$ ]]; then
  target="${BASH_REMATCH[1]}"
  range_cache_fresh=0
  if [[ -r $cache_file ]]; then
    read -r bus maximum range_cached_at <"$cache_file" || true
  fi

  if [[ $bus =~ ^[0-9]+$ && $maximum =~ ^[0-9]+$ && $range_cached_at =~ ^[0-9]+$ ]] && (( maximum > 0 )); then
    now=$(date +%s)
    if (( range_cached_at <= now && now - range_cached_at < range_cache_seconds )); then
      range_cache_fresh=1
    fi
  fi

  if (( ! range_cache_fresh )); then
    read -r bus current maximum < <(read_brightness) || exit 1
  fi
elif [[ $step =~ ^\+([0-9]+)%$ ]]; then
  read -r bus current maximum < <(read_brightness) || exit 1
  [[ -n ${bus:-} && -n ${current:-} && -n ${maximum:-} ]] || exit 1
  (( percent = (current * 100 + maximum / 2) / maximum ))
  amount="${BASH_REMATCH[1]}"
  if (( amount == 5 && percent < 5 )); then
    (( target = percent + 1 ))
  else
    (( target = percent + amount ))
  fi
elif [[ $step =~ ^([0-9]+)%-$ ]]; then
  read -r bus current maximum < <(read_brightness) || exit 1
  [[ -n ${bus:-} && -n ${current:-} && -n ${maximum:-} ]] || exit 1
  (( percent = (current * 100 + maximum / 2) / maximum ))
  amount="${BASH_REMATCH[1]}"
  if (( amount == 5 && percent <= 5 )); then
    (( target = percent - 1 ))
  else
    (( target = percent - amount ))
  fi
else
  exit 1
fi

(( target < 1 )) && target=1
(( target > 100 )) && target=100
(( raw_target = (target * maximum + 50) / 100 ))

if ! ddcutil --bus "$bus" --skip-ddc-checks --noverify setvcp 10 "$raw_target" >/dev/null 2>&1; then
  rm -f "$cache_file"
  exit 1
fi

printf '%s\n' "$target"
SH

chmod +x /app/bin/omarchy-brightness-display /app/bin/omarchy-brightness-display-ddc
