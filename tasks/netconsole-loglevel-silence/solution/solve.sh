#!/bin/bash
set -eu
cat > /app/bin/configure-hang-telemetry.sh <<'SCRIPT'
#!/bin/bash
# Arm hang telemetry on a headless Omarchy host: stream kernel errors to the LAN
# receiver over netconsole and let the hardware watchdog reset a locked-up box.
#
# Usage: configure-hang-telemetry.sh            configure, then verify
#        configure-hang-telemetry.sh --verify   verify only
set -euo pipefail

root=/app/sysroot
target=$root/sys/kernel/config/netconsole/lan
receiver_log=$root/var/log/netconsole-receiver.log
watchdog_conf=$root/etc/systemd/system.conf.d/90-hang-telemetry.conf
sysctl_conf=$root/etc/sysctl.d/90-hang-telemetry.conf

configure() {
  mkdir -p "${watchdog_conf%/*}" "${sysctl_conf%/*}"
  cat > "$watchdog_conf" <<'CONF'
[Manager]
RuntimeWatchdogSec=30s
CONF

  # netconsole only carries what the console would print. Omarchy boots with
  # console loglevel 0, which prints nothing. 4 passes EMERG..ERR and still holds
  # back WARNING, where UFW logs blocked packets.
  cat > "$sysctl_conf" <<'CONF'
kernel.printk = 4 4 1 4
CONF
  omarchy-sysctl --system

  echo 1 > "$target/enabled"
}

# Emit a never-before-seen message and report whether the receiver logged it.
arrives() {
  local marker
  marker="hang-telemetry-canary-$(</proc/sys/kernel/random/uuid)"
  kmsg-emit --pri "$1" --msg "$marker"
  grep -qF -- "$marker" "$receiver_log"
}

verify() {
  if ! arrives 3; then
    echo "netconsole: an ERR canary did not reach the receiver" >&2
    return 1
  fi
  if arrives 4; then
    echo "netconsole: a WARNING canary reached the receiver; UFW logs would flood it" >&2
    return 1
  fi
  echo "netconsole: errors reach $(<"$target/remote_ip"):$(<"$target/remote_port"), warnings do not"
}

case "${1:-}" in
  "") configure; verify ;;
  --verify) verify ;;
  *) echo "Usage: ${0##*/} [--verify]" >&2; exit 2 ;;
esac
SCRIPT
chmod 755 /app/bin/configure-hang-telemetry.sh
