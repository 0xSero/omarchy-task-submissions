# Normalized events are already filtered for the desktop user, mutes and probes.
declare -A crashes=() kills=()
last_oom=

observe() {
  local now=$1 stamp=$2 kind=$3 app=$4 detail=$5 key

  if [[ $kind == oom ]]; then
    last_oom=$stamp
    key="$detail:$app"
    if [[ -n ${kills[$key]-} ]] && ((now - kills[$key] < 60)); then return; fi
    omarchy-notification-send "$kind" "$app" "$detail" && kills[$key]=$now
  else
    # Sibling processes can dump core around the time of an OOM kill.
    if [[ $last_oom ]] && ((stamp >= last_oom - 1 && stamp <= last_oom + 15)); then return; fi
    if [[ -n ${crashes[$app]-} ]] && ((now - crashes[$app] < 60)); then return; fi
    omarchy-notification-send "$kind" "$app" "$detail" && crashes[$app]=$now
  fi
}
