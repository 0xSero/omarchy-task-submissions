#!/bin/bash
set -eu

cat > /app/lib/bluetooth_select.py <<'PY'
"""Selection and retry helpers modeled on omarchy-bluetooth-audio Model.js and Panel.qml."""

from __future__ import annotations

from typing import Any, Mapping, Optional, Sequence


def _normalize_mac(value: Optional[str]) -> str:
    if not value:
        return ""
    return value.strip().upper().replace("-", ":").replace("_", ":")


def _is_bluetooth_node(node: Mapping[str, Any]) -> bool:
    api = (node.get("api") or "").strip().lower()
    name = (node.get("name") or "").strip().lower()
    dev = (node.get("device_name") or "").strip().lower()
    if api:
        return api in ("bluez", "bluez5", "bluetooth")
    return name.startswith("bluez_") or dev.startswith("bluez_")


def resolve_device_action(
    rows: Sequence[Mapping[str, Any]],
    selected_object_path: str,
    action: str,
) -> Optional[dict[str, Any]]:
    """Resolve the device row strictly by BlueZ object path; expire if missing."""
    if not selected_object_path:
        return None
    for row in rows:
        if row.get("object_path") == selected_object_path:
            return {
                "action": action,
                "object_path": row["object_path"],
                "adapter": row.get("adapter") or row["object_path"].rsplit("/dev_", 1)[0],
                "address": row["address"],
            }
    return None


def _match_node(device: Mapping[str, Any], nodes: Sequence[Mapping[str, Any]]) -> Optional[dict[str, Any]]:
    target_name = (device.get("name") or "").strip().lower()
    target_mac = _normalize_mac(device.get("address"))
    mac_underscore = target_mac.replace(":", "_")

    bt_nodes = [n for n in nodes if _is_bluetooth_node(n)]

    # Pass 1: exact Bluetooth identity match across all Bluetooth candidates.
    if target_mac:
        for node in bt_nodes:
            node_mac = _normalize_mac(node.get("mac"))
            node_name = (node.get("name") or "").upper()
            dev_name = (node.get("device_name") or "").upper()
            if (
                node_mac == target_mac
                or (mac_underscore and (mac_underscore in node_name or mac_underscore in dev_name))
                or target_mac in node_name
                or target_mac in dev_name
            ):
                return dict(node)

    # Pass 2: display-name fallback only for a single unambiguous Bluetooth candidate.
    if target_name:
        by_name = [
            node for node in bt_nodes
            if (node.get("description") or "").strip().lower() == target_name
        ]
        if len(by_name) == 1:
            return dict(by_name[0])

    return None


def select_audio_endpoints(
    device: Mapping[str, Any],
    sinks: Sequence[Mapping[str, Any]],
    sources: Sequence[Mapping[str, Any]],
) -> dict[str, Optional[dict[str, Any]]]:
    """Select the Bluetooth PipeWire output sink and input source for a device."""
    return {
        "sink": _match_node(device, sinks),
        "source": _match_node(device, sources),
    }


def choose_retry_action(device: Mapping[str, Any], auth_failed: bool = False) -> str:
    """Decide whether Retry should run 'connect' or 'pair'."""
    paired = bool(device.get("paired"))
    bonded = bool(device.get("bonded"))
    if auth_failed and not bonded:
        return "pair"
    if paired or bonded:
        return "connect"
    return "pair"
PY

cat > /app/bin/bluetooth-device-action <<'SH'
#!/bin/bash
set -euo pipefail

action="${1:-}"
device_path="${2:-}"
address="${3:-}"

[[ -n $action && -n $device_path ]] || {
  echo "Usage: bluetooth-device-action <pair|connect|disconnect|forget> <object_path> [address]" >&2
  exit 2
}

adapter_path="${device_path%/dev_*}"
active_control_pid=""
bluez_attempt_started=false

disconnect_cleanup_failed() {
  local status="$1"
  local output="$2"
  local lower="${output,,}"

  if [[ $lower == *notconnected* || $lower == *"not connected"* \
      || $lower == *doesnotexist* || $lower == *"does not exist"* \
      || $lower == *unknownobject* || $lower == *"unknown object"* \
      || $lower == *"no such object"* ]]; then
    return 1
  fi
  if (( status != 0 )) || [[ $lower == *org.bluez.error* \
      || $lower == *org.freedesktop.dbus.error* \
      || $lower == *"failed to "* || $lower == *"call failed"* \
      || $lower == *"not available"* || $lower == error:* ]]; then
    return 0
  fi
  return 1
}

cancel_active_control() {
  trap ':' INT TERM HUP
  if [[ -n $active_control_pid ]]; then
    kill -TERM "$active_control_pid" >/dev/null 2>&1 || true
    wait "$active_control_pid" >/dev/null 2>&1 || true
    active_control_pid=""
  fi
  if [[ $bluez_attempt_started == true && ( $action == pair || $action == connect ) ]]; then
    local disconnect_output="" disconnect_status=0
    if [[ $action == pair ]]; then
      timeout --kill-after=1s 2s busctl call org.bluez "$device_path" \
        org.bluez.Device1 CancelPairing >/dev/null 2>&1 9>&- || true
    fi
    disconnect_output=$(timeout --kill-after=1s 2s busctl call org.bluez "$device_path" \
      org.bluez.Device1 Disconnect 2>&1 9>&-) || disconnect_status=$?
    if disconnect_cleanup_failed "$disconnect_status" "$disconnect_output"; then
      echo "Cancellation cleanup failed: ${disconnect_output:-exit $disconnect_status}" >&2
      exit 131
    fi
  fi
  exit 130
}

trap cancel_active_control INT TERM HUP

acquire_mutation_lock() {
  local lock_dir="${XDG_RUNTIME_DIR:-/tmp}"
  local lock_file="${lock_dir}/omarchy-bluetooth-mutation.lock"
  local deadline=$(( $(date +%s) + 30 ))
  local old_umask
  mkdir -p "$lock_dir"
  old_umask=$(umask)
  umask 077
  exec 9>>"$lock_file"
  umask "$old_umask"
  while ! flock -n 9; do
    if (( $(date +%s) >= deadline )); then
      echo "Timed out waiting for Bluetooth mutation lock" >&2
      exit 1
    fi
    sleep 0.02 9>&- &
    active_control_pid=$!
    wait "$active_control_pid" || true
    active_control_pid=""
  done
}

run_busctl() {
  busctl "$@" 9>&- &
  active_control_pid=$!
  local status=0
  wait "$active_control_pid" || status=$?
  active_control_pid=""
  return "$status"
}

is_bonded() {
  local out
  out=$(busctl get-property org.bluez "$device_path" org.bluez.Device1 Bonded 2>/dev/null 9>&-) || return 1
  [[ $out == "b true" ]]
}

trust_device() {
  run_busctl set-property org.bluez "$device_path" org.bluez.Device1 Trusted b true
}

acquire_mutation_lock

case "$action" in
pair)
  bluez_attempt_started=true
  run_busctl call org.bluez "$device_path" org.bluez.Device1 Pair
  if is_bonded; then
    trust_device
  fi
  run_busctl call org.bluez "$device_path" org.bluez.Device1 Connect
  ;;
connect)
  bluez_attempt_started=true
  run_busctl call org.bluez "$device_path" org.bluez.Device1 Connect
  ;;
disconnect)
  run_busctl call org.bluez "$device_path" org.bluez.Device1 Disconnect
  ;;
forget)
  [[ $adapter_path != "$device_path" && -n $adapter_path ]] || {
    echo "Invalid BlueZ device path: $device_path" >&2
    exit 2
  }
  run_busctl call org.bluez "$adapter_path" org.bluez.Adapter1 RemoveDevice o "$device_path"
  ;;
*)
  echo "Unknown action: $action" >&2
  exit 2
  ;;
esac
SH

cat > /app/bin/audio-profile-set <<'SH'
#!/bin/bash
set -euo pipefail

card="${1:-}"
target_profile="${2:-}"
expected_sinks="${3:-0}"
expected_sources="${4:-0}"
poll_interval="${POLL_INTERVAL_SEC:-0.02}"
max_ticks="${MAX_TICKS:-12}"

[[ -n $card && -n $target_profile ]] || {
  echo "Usage: audio-profile-set <card> <profile> <expected_sinks> <expected_sources>" >&2
  exit 2
}

[[ $expected_sinks =~ ^[0-9]+$ && $expected_sources =~ ^[0-9]+$ ]] || {
  echo "Expected counts must be non-negative integers" >&2
  exit 2
}

endpoint_filter='
  def belongs_to_card($card_index; $card_name):
    ((.properties["device.name"] // "") == $card_name)
    or (((.properties["device.name"] // "") == "")
      and ((.card // -1) == $card_index));
  [.[] | select(belongs_to_card($card_index; $card_name)) | {index, name, mute}]
'

read_json_array() {
  local kind="$1"
  local payload
  payload=$(pactl -f json list "$kind" 2>/dev/null) || return 1
  jq -e 'type == "array"' <<<"$payload" >/dev/null 2>&1 || return 1
  printf '%s\n' "$payload"
}

read_card_info() {
  local cards_json
  cards_json=$(read_json_array cards) || return 1
  jq -ec --arg card "$card" 'first(.[] | select(.name == $card))' <<<"$cards_json"
}

project_endpoints() {
  local kind="$1"
  local cidx="$2"
  local payload
  payload=$(read_json_array "$kind") || return 1
  jq -c --argjson card_index "$cidx" --arg card_name "$card" "$endpoint_filter" <<<"$payload"
}

mute_unmuted() {
  local kind="$1"
  local states="$2"
  local idx muted
  while IFS=$'\t' read -r idx muted; do
    [[ -n $idx && $muted == false ]] || continue
    pactl "set-${kind}-mute" "$idx" true >/dev/null 2>&1 || true
  done < <(jq -r '.[] | [.index, .mute] | @tsv' <<<"$states")
}

restore_unmuted() {
  local kind="$1"
  local states="$2"
  local idx muted
  while IFS=$'\t' read -r idx muted; do
    [[ -n $idx && $muted == false ]] || continue
    pactl "set-${kind}-mute" "$idx" false >/dev/null 2>&1 || true
  done < <(jq -r '.[] | [.index, .mute] | @tsv' <<<"$states")
}

restore_by_old_states() {
  local kind="$1"
  local old_states="$2"
  local current_states="$3"
  local count i old_mute new_idx
  count=$(jq 'length' <<<"$current_states")
  for (( i = 0; i < count; i++ )); do
    new_idx=$(jq -r --argjson i "$i" '.[$i].index' <<<"$current_states")
    old_mute=$(jq -r --argjson i "$i" 'if ($i < length) then .[$i].mute else "false" end' <<<"$old_states")
    if [[ $old_mute == false ]]; then
      pactl "set-${kind}-mute" "$new_idx" false >/dev/null 2>&1 || true
    fi
  done
}

card_info=$(read_card_info) || {
  echo "Audio card is not available" >&2
  exit 1
}

card_index=$(jq -r '.index' <<<"$card_info")
old_profile=$(jq -r '.active_profile // ""' <<<"$card_info")
old_sinks=$(project_endpoints sinks "$card_index") || {
  echo "Failed to read initial sinks" >&2
  exit 1
}
old_sources=$(project_endpoints sources "$card_index") || {
  echo "Failed to read initial sources" >&2
  exit 1
}

rollback() {
  if [[ -n $old_profile ]]; then
    pactl set-card-profile "$card" "$old_profile" >/dev/null 2>&1 || true
    local rtick=0 rstable=0 rcard ridx ractive rsinks rsources
    local old_sink_count old_source_count
    old_sink_count=$(jq 'length' <<<"$old_sinks")
    old_source_count=$(jq 'length' <<<"$old_sources")
    while (( rtick < max_ticks )); do
      rtick=$((rtick + 1))
      if rcard=$(read_card_info) \
          && ridx=$(jq -r '.index' <<<"$rcard") \
          && ractive=$(jq -r '.active_profile // ""' <<<"$rcard") \
          && rsinks=$(project_endpoints sinks "$ridx") \
          && rsources=$(project_endpoints sources "$ridx"); then
        if [[ $ractive == "$old_profile" \
            && $(jq 'length' <<<"$rsinks") -eq $old_sink_count \
            && $(jq 'length' <<<"$rsources") -eq $old_source_count ]]; then
          rstable=$((rstable + 1))
          if (( rstable >= 2 )); then
            restore_by_old_states sink "$old_sinks" "$rsinks"
            restore_by_old_states source "$old_sources" "$rsources"
            return 0
          fi
        else
          rstable=0
        fi
      else
        rstable=0
      fi
      sleep "$poll_interval"
    done
  fi
  restore_unmuted sink "$old_sinks"
  restore_unmuted source "$old_sources"
}

mute_unmuted sink "$old_sinks"
mute_unmuted source "$old_sources"

if ! pactl set-card-profile "$card" "$target_profile" >/dev/null 2>&1; then
  rollback
  echo "Failed to set profile $target_profile" >&2
  exit 1
fi

stable=0
tick=0
new_sinks="[]"
new_sources="[]"

while (( tick < max_ticks )); do
  tick=$((tick + 1))
  if cur_card=$(read_card_info) \
      && cur_index=$(jq -r '.index' <<<"$cur_card") \
      && active_now=$(jq -r '.active_profile // ""' <<<"$cur_card") \
      && new_sinks=$(project_endpoints sinks "$cur_index") \
      && new_sources=$(project_endpoints sources "$cur_index"); then
    sink_count=$(jq 'length' <<<"$new_sinks")
    source_count=$(jq 'length' <<<"$new_sources")
    if [[ $active_now == "$target_profile" \
        && $sink_count -eq $expected_sinks \
        && $source_count -eq $expected_sources ]]; then
      stable=$((stable + 1))
      if (( stable >= 2 )); then
        restore_by_old_states sink "$old_sinks" "$new_sinks"
        restore_by_old_states source "$old_sources" "$new_sources"
        exit 0
      fi
    else
      stable=0
    fi
  else
    stable=0
  fi
  sleep "$poll_interval"
done

rollback
echo "Timed out confirming profile $target_profile" >&2
exit 1
SH

chmod +x /app/bin/bluetooth-device-action /app/bin/audio-profile-set
