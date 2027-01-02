#!/bin/bash
set -eu
cd /app
cat > watch.sh <<'WATCH'
# A printed id identifies the request. The shell decides whether it kept it.
admitted() {
  local ticket answer
  ticket=$(omarchy-notification-send -p "$@") || return 1
  [[ $ticket =~ ^[1-9][0-9]{0,9}$ ]] && ((ticket <= 4294967295)) || return 1
  answer=$(omarchy-shell notifications hasId "$ticket") || return 1
  [[ $answer == yes ]]
}

# Normalized events are already filtered for the desktop user, mutes and probes.
declare -A crashes=() kills=()
last_oom=

observe() {
  local now=$1 stamp=$2 kind=$3 app=$4 detail=$5 key

  if [[ $kind == oom ]]; then
    last_oom=$stamp
    key="$detail:$app"
    if [[ -n ${kills[$key]-} ]] && ((now - kills[$key] < 60)); then return; fi
    admitted "$kind" "$app" "$detail" && kills[$key]=$now
  else
    # Sibling processes can dump core around the time of an OOM kill.
    if [[ $last_oom ]] && ((stamp >= last_oom - 1 && stamp <= last_oom + 15)); then return; fi
    if [[ -n ${crashes[$app]-} ]] && ((now - crashes[$app] < 60)); then return; fi
    admitted "$kind" "$app" "$detail" && crashes[$app]=$now
  fi
}
WATCH
cat > deck.py <<'DECK'
"""The shell receives a read-only snapshot. Numbers are D-Bus ids, not slots."""


def query(method, number, state):
    if method == "count":
        return str(len(state["visible"]))
    if method == "hasId":
        for slot, current in state["reserved"].items():
            if current == number and slot in state["attached"]:
                return "yes"
        return "no"
    return "unknown"
DECK
