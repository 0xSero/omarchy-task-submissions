#!/bin/bash
set -eu
cat > /app/bin/omarchy-converge-services.sh <<'SH'
#!/bin/bash
# Converge the Omarchy user services on one host. Safe to run repeatedly.
#
# Usage: omarchy-converge-services.sh [HOST_ROOT]
#
#   HOST_ROOT          host tree to converge (argument or environment)
#   SYSTEMD_STATE_DIR  user manager state, default $HOST_ROOT/systemd
#   DRM_DIR            display connectors, default $HOST_ROOT/sys/class/drm
set -euo pipefail

HOST_ROOT="${1:-${HOST_ROOT:-}}"
export SYSTEMD_STATE_DIR="${SYSTEMD_STATE_DIR:-$HOST_ROOT/systemd}"
export DRM_DIR="${DRM_DIR:-$HOST_ROOT/sys/class/drm}"

has_connected_display() {
  local status_file status
  for status_file in "$DRM_DIR"/card*-*/status; do
    [[ -r $status_file ]] || continue
    read -r status < "$status_file" || true
    # Compare the whole word: "disconnected" contains "connected".
    [[ $status == connected ]] && return 0
  done
  return 1
}

# Services every host runs.
for unit in omarchy-bar.service automation-browser-xvfb.service; do
  systemctl --user enable --now "$unit"
done

# The hidden Wayland browser spins against a compositor with no outputs. The
# session target wants it, which starts even a disabled unit, so mask it there.
if has_connected_display; then
  systemctl --user unmask omarchy-browser-prewarm.service
  systemctl --user enable --now omarchy-browser-prewarm.service
else
  systemctl --user mask --now omarchy-browser-prewarm.service
fi

echo "Converged user services in $SYSTEMD_STATE_DIR"
SH
chmod 755 /app/bin/omarchy-converge-services.sh
