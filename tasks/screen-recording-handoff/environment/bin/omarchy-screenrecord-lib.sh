#!/bin/bash
# Shared paths and helpers for the Omarchy screen recording commands.
# Sourced by the commands; do not run it directly.

RUNTIME_DIR="${XDG_RUNTIME_DIR:-${XDG_STATE_HOME:-$HOME/.local/state}/omarchy}"
STATE_DIR="$RUNTIME_DIR/omarchy-screenrecord"
PID_FILE="$STATE_DIR/pid"
CLIP_FILE="$STATE_DIR/clip"

resolve_output_dir() {
  if [[ -f $HOME/.config/user-dirs.dirs ]]; then
    # shellcheck disable=SC1091
    source "$HOME/.config/user-dirs.dirs"
  fi
  printf '%s\n' "${OMARCHY_SCREENRECORD_DIR:-${XDG_VIDEOS_DIR:-$HOME/Videos}}"
}

recorder_running() {
  local pid="$1"
  [[ $pid =~ ^[0-9]+$ ]] || return 1
  kill -0 "$pid" 2>/dev/null || return 1
  [[ -r /proc/$pid/cmdline ]] || return 1
  tr '\0' ' ' <"/proc/$pid/cmdline" 2>/dev/null | grep -q 'gpu-screen-recorder'
}

finalize_recording() {
  local latest="$1" processed
  [[ -f $latest ]] || return 0

  processed="${latest%.mp4}-processed.mp4"
  # Trim the first frame and move the MP4 index to the front; one pass.
  if ffmpeg -y -i "$latest" -c:v copy -movflags +faststart "$processed" 2>/dev/null; then
    mv -- "$processed" "$latest"
  else
    rm -f -- "$processed"
  fi
}
