#!/bin/bash
set -eu

cat > /app/bin/omarchy-screenrecord-lib.sh <<'SH'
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

# True only while the saved pid is still the recorder this script started.
# A dead recorder whose pid now belongs to another program is not one.
recorder_running() {
  local pid="$1" cmd
  [[ $pid =~ ^[0-9]+$ ]] || return 1
  kill -0 "$pid" 2>/dev/null || return 1
  [[ -r /proc/$pid/cmdline ]] || return 1
  cmd=$(tr '\0' ' ' <"/proc/$pid/cmdline" 2>/dev/null) || return 1
  [[ $cmd == *gpu-screen-recorder* ]]
}

clear_state() {
  rm -f "$PID_FILE" "$CLIP_FILE"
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
SH

cat > /app/bin/omarchy-screenrecord-start <<'SH'
#!/bin/bash
# omarchy:summary=Start a screen recording
# omarchy:hidden=true
set -u

source "$(dirname -- "${BASH_SOURCE[0]}")/omarchy-screenrecord-lib.sh"

OUTPUT_DIR=$(resolve_output_dir)

STUB_LOG="${STUB_LOG:-/dev/null}"
if [[ ! -d $OUTPUT_DIR ]]; then
  omarchy-notification-send -u critical "$(omarchy-i18n capture.noRecordingDir "$OUTPUT_DIR")"
  exit 1
fi

mkdir -p "$STATE_DIR" || exit 1

if [[ -r $PID_FILE ]]; then
  running=$(cat "$PID_FILE" 2>/dev/null)
  if recorder_running "$running"; then
    echo "A recording is already running." >&2
    exit 1
  fi
fi
clear_state

# Keep the usual name when it is free; otherwise the next free -N suffix.
stamp=$(date +'%Y-%m-%d_%H-%M-%S')
base="$OUTPUT_DIR/screenrecording-$stamp"
filename="$base.mp4"
suffix=1
while [[ -e $filename || -L $filename ]]; do
  filename="$base-$suffix.mp4"
  suffix=$((suffix + 1))
done

# gpu-screen-recorder creates its output file as soon as it is recording.
gpu-screen-recorder -w region:1920x1080+0+0 -o "$filename" 9>&- >/dev/null 2>&1 &
pid=$!

ticks=0
while kill -0 "$pid" 2>/dev/null && [[ ! -f $filename ]]; do
  if (( ++ticks > 75 )); then
    break
  fi
  sleep 0.2
done

if (( ticks <= 75 )) && recorder_running "$pid" && [[ -f $filename ]]; then
  tmp_pid=$(mktemp "$STATE_DIR/.pid.XXXXXX") || exit 1
  tmp_clip=$(mktemp "$STATE_DIR/.clip.XXXXXX") || { rm -f "$tmp_pid"; exit 1; }
  printf '%s\n' "$pid" >"$tmp_pid"
  printf '%s\n' "$filename" >"$tmp_clip"
  mv -f "$tmp_pid" "$PID_FILE"
  mv -f "$tmp_clip" "$CLIP_FILE"
  omarchy-shell -q omarchy.indicators refresh >/dev/null 2>&1 || true
  exit 0
fi

kill -TERM "$pid" 2>/dev/null
rm -f "$filename"
clear_state
exit 1
SH

cat > /app/bin/omarchy-screenrecord-stop <<'SH'
#!/bin/bash
# omarchy:summary=Stop a screen recording
# omarchy:hidden=true
set -u

source "$(dirname -- "${BASH_SOURCE[0]}")/omarchy-screenrecord-lib.sh"

pid=$(cat "$PID_FILE" 2>/dev/null)
clip=$(cat "$CLIP_FILE" 2>/dev/null)
if [[ -z ${pid:-} ]] || ! recorder_running "$pid"; then
  clear_state
  echo "No recording is running." >&2
  exit 1
fi

kill -INT "$pid" 2>/dev/null
count=0
while recorder_running "$pid" && (( count < 50 )); do
  sleep 0.1
  count=$((count + 1))
done
if recorder_running "$pid"; then
  kill -KILL "$pid" 2>/dev/null
fi

clear_state

if [[ -z ${clip:-} || ! -f $clip ]]; then
  exit 1
fi

# The path saved when the recording started, not the folder preferred now.
finalize_recording "$clip"
printf '%s\n' "$clip"
omarchy-notification-send "$(omarchy-i18n capture.recordingSaved)" "$(basename -- "$clip")"
exit 0
SH

cat > /app/bin/omarchy-screenrecord-status <<'SH'
#!/bin/bash
# omarchy:summary=Show whether a screen recording is running
# omarchy:hidden=true
set -u

source "$(dirname -- "${BASH_SOURCE[0]}")/omarchy-screenrecord-lib.sh"

pid=$(cat "$PID_FILE" 2>/dev/null)
if [[ -n ${pid:-} ]] && recorder_running "$pid"; then
  clip=$(cat "$CLIP_FILE" 2>/dev/null)
  printf 'recording %s\n' "$clip"
else
  printf 'idle\n'
fi
exit 0
SH

chmod 755 /app/bin/omarchy-screenrecord-start /app/bin/omarchy-screenrecord-stop /app/bin/omarchy-screenrecord-status
chmod 644 /app/bin/omarchy-screenrecord-lib.sh
