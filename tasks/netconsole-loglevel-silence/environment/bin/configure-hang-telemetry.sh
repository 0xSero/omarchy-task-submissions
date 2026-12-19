#!/bin/bash
# Arm hang telemetry on a headless Omarchy host: stream kernel errors to the LAN
# receiver over netconsole and let the hardware watchdog reset a locked-up box.
#
# Usage: configure-hang-telemetry.sh            configure, then verify
#        configure-hang-telemetry.sh --verify   verify only
set -euo pipefail

root=/app/sysroot
target=$root/sys/kernel/config/netconsole/lan
watchdog_conf=$root/etc/systemd/system.conf.d/90-hang-telemetry.conf

configure() {
  mkdir -p "${watchdog_conf%/*}"
  cat > "$watchdog_conf" <<'CONF'
[Manager]
WatchdogSec=30s
CONF

  echo 1 > "$target/enabled"
}

verify() {
  if [[ $(<"$target/enabled") == 1 ]]; then
    echo "netconsole: enabled, streaming to $(<"$target/remote_ip"):$(<"$target/remote_port")"
  else
    echo "netconsole: target is not enabled" >&2
    return 1
  fi
}

case "${1:-}" in
  "") configure; verify ;;
  --verify) verify ;;
  *) echo "Usage: ${0##*/} [--verify]" >&2; exit 2 ;;
esac
