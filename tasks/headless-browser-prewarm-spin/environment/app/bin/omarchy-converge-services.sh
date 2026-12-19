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

# Services every host runs.
for unit in omarchy-bar.service automation-browser-xvfb.service; do
  systemctl --user enable --now "$unit"
done

# The prewarmed browser is only a convenience, so do not autostart it.
systemctl --user disable omarchy-browser-prewarm.service

echo "Converged user services in $SYSTEMD_STATE_DIR"
