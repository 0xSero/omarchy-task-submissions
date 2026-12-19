#!/bin/bash
set -euo pipefail

cat > /app/bin/omarchy-v4l2-apply <<'EOF'
#!/bin/sh
# Apply a per-camera V4L2 control profile. udev runs this as root on
# add|change of a video4linux index-0 node and passes device properties in the
# environment (ID_VENDOR_ID, ID_MODEL_ID, ID_SERIAL_SHORT).
#
# Lookup order: <vid>-<pid>-<serial>.conf, then <vid>-<pid>.conf.
# No profile: exit 0 and touch nothing. A profile holds one `control=value`
# per line; `#` starts a comment. Auto/mode controls are set first because
# they gate the manual values; the rest follow in file order. Rejected lines
# warn and are skipped without aborting the remaining controls.
set -u

PROFILE_DIR="${OMARCHY_V4L2_PROFILE_DIR:-/etc/omarchy/v4l2-profiles}"
V4L2_CTL="${OMARCHY_V4L2_CTL:-/usr/bin/v4l2-ctl}"
LOGGER="${OMARCHY_V4L2_LOGGER:-/usr/bin/logger}"
dev="${1:-}"
vid="${ID_VENDOR_ID:-}"
pid="${ID_MODEL_ID:-}"
serial="${ID_SERIAL_SHORT:-}"

warn() {
  "$LOGGER" -t omarchy-v4l2-apply -p user.warning -- "$*" 2>/dev/null || true
  echo "omarchy-v4l2-apply: $*" >&2
}

valid_hex4() {
  case "$1" in
    [0-9a-fA-F][0-9a-fA-F][0-9a-fA-F][0-9a-fA-F]) return 0 ;;
    *) return 1 ;;
  esac
}

[ -n "$dev" ] && [ -n "$vid" ] && [ -n "$pid" ] || exit 0
valid_hex4 "$vid" || exit 0
valid_hex4 "$pid" || exit 0
case "$serial" in
  "" | *[!A-Za-z0-9._-]* | *..*) serial="" ;;
esac

profile=""
if [ -n "$serial" ] && [ -f "$PROFILE_DIR/$vid-$pid-$serial.conf" ]; then
  profile="$PROFILE_DIR/$vid-$pid-$serial.conf"
elif [ -f "$PROFILE_DIR/$vid-$pid.conf" ]; then
  profile="$PROFILE_DIR/$vid-$pid.conf"
fi
[ -n "$profile" ] || exit 0

# Pass 1 sets auto/mode controls, pass 2 the rest; both keep file order.
for pass in auto rest; do
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%%#*}"
    line="$(printf '%s' "$line" | tr -d ' \t\r')"
    [ -n "$line" ] || continue
    case "$line" in
      *=*) ;;
      *)
        [ "$pass" = auto ] && warn "$profile: skipped bad line: $line"
        continue
        ;;
    esac
    name="${line%%=*}"
    value="${line#*=}"
    valid=1
    case "$name" in
      "" | [!a-z]* | *[!a-z0-9_]*) valid=0 ;;
    esac
    [ -n "$value" ] || valid=0
    if [ "$valid" -ne 1 ]; then
      [ "$pass" = auto ] && warn "$profile: skipped bad line: $line"
      continue
    fi
    case "${line%%=*}" in
      *_automatic* | auto_* | *_auto) kind=auto ;;
      *) kind=rest ;;
    esac
    [ "$kind" = "$pass" ] || continue
    out="$("$V4L2_CTL" -d "$dev" -c "$line" 2>&1)" || warn "$dev: skipped $line: $out"
  done < "$profile"
done
exit 0
EOF
chmod 755 /app/bin/omarchy-v4l2-apply

cat > /app/etc/udev/rules.d/90-omarchy-v4l2-profiles.rules <<'EOF'
# Apply a per-camera V4L2 control profile from /etc/omarchy/v4l2-profiles/
# (vendor:product, plus serial when present). Capture nodes only; cameras with
# no profile are left alone by the helper.
ACTION=="add|change", SUBSYSTEM=="video4linux", ATTR{index}=="0", ENV{ID_VENDOR_ID}=="?*", \
  RUN+="/app/bin/omarchy-v4l2-apply $devnode"
EOF
chmod 644 /app/etc/udev/rules.d/90-omarchy-v4l2-profiles.rules
