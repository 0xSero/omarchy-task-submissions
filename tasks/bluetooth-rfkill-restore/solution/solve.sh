#!/bin/bash
# Reference fix.
# 1. The guard no longer infers "toggle in progress" from other switches being
#    unblocked: a restore of saved state after an unclean shutdown, or any stray
#    unblock, looks exactly the same. The toggle now says so explicitly with a
#    marker in the user's runtime dir (the guard runs from udev without the
#    session environment, so the path is fixed) that only counts while fresh.
# 2. The udev rule also fires on "change": a restore flips an existing switch,
#    it does not add one.
set -eu

cat > /usr/local/bin/bluetooth-rfkill-guard <<'EOF'
#!/bin/bash
# Called by udev (/etc/udev/rules.d/90-bluetooth-boot-block.rules) with the
# kernel name of the rfkill device that triggered the event.
#
# Bluetooth must only come on through bluetooth-toggle (Super+Shift+B). While
# the toggle is deliberately turning it on it keeps a marker file; the
# controller re-enumerates during that window and must be left alone. Any other
# unblock (saved state restored after a clean or unclean shutdown, a stray
# `rfkill unblock`, a new switch appearing unblocked) is blocked again.
# A marker older than STALE_SECONDS is a leftover from a crashed toggle.
set -u
MARKER=/run/user/1000/bluetooth-toggle.active
STALE_SECONDS=25

if [ -e "$MARKER" ]; then
  age=$(( $(date +%s) - $(stat -c %Y "$MARKER" 2>/dev/null || echo 0) ))
  if [ "$age" -ge 0 ] && [ "$age" -lt "$STALE_SECONDS" ]; then
    logger -t bluetooth-rfkill-guard "${1:-?} ${ACTION:-}: toggle in progress, leaving it alone"
    exit 0
  fi
fi

logger -t bluetooth-rfkill-guard "${1:-?} ${ACTION:-}: blocking bluetooth"
exec /usr/bin/rfkill block bluetooth
EOF
chmod 755 /usr/local/bin/bluetooth-rfkill-guard

cat > /etc/udev/rules.d/90-bluetooth-boot-block.rules <<'EOF'
# Keep the Bluetooth radio off unless bluetooth-toggle turned it on: new
# switches (hci0 appears unblocked after boot) and existing switches changing
# state (systemd-rfkill restoring saved state, stray unblocks).
ACTION=="add|change", SUBSYSTEM=="rfkill", ENV{RFKILL_TYPE}=="bluetooth", RUN+="/usr/local/bin/bluetooth-rfkill-guard %k"
EOF

python3 - <<'PY'
p = "/home/demo/.local/bin/bluetooth-toggle"
s = open(p).read()
s = s.replace("set -u\n", """set -u

# While this exists (and is fresh) bluetooth-rfkill-guard lets the radio come up.
MARKER="${XDG_RUNTIME_DIR:-/run/user/1000}/bluetooth-toggle.active"
trap 'rm -f "$MARKER"' EXIT
""", 1)
s = s.replace("turn_on() {\n", "turn_on() {\n  : > \"$MARKER\"\n", 1)
open(p, "w").write(s)
PY
grep -q 'MARKER' /home/demo/.local/bin/bluetooth-toggle
