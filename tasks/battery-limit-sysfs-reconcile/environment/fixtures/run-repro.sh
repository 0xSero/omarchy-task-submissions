#!/bin/bash
set -euo pipefail

# Synthetic reproduction of UPower/sysfs disagreement + Bluetooth mouse decoy.
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

mkdir -p "$tmp/bin" "$tmp/sys/BAT0" "$tmp/state"
echo 100 > "$tmp/sys/BAT0/charge_control_end_threshold"

cat > "$tmp/bin/busctl" <<'EOF'
#!/bin/bash
if [[ $1 == "--no-pager" && $2 == "tree" ]]; then
  printf '/org/freedesktop/UPower/devices/battery_hidpp_battery_0\n/org/freedesktop/UPower/devices/battery_BAT0\n'
  exit 0
fi
if [[ $1 == "get-property" ]]; then
  path=$3 prop=$5
  case "$path:$prop" in
    *hidpp*:PowerSupply) echo 'b false' ;;
    *hidpp*:ChargeThresholdSupported) echo 'b true' ;;
    *hidpp*:ChargeThresholdEnabled) echo 'b false' ;;
    *BAT0:PowerSupply) echo 'b true' ;;
    *BAT0:ChargeThresholdSupported) echo 'b true' ;;
    *BAT0:ChargeThresholdEnabled) echo 'b true' ;;
    *BAT0:NativePath) echo 's "BAT0"' ;;
    *BAT0:ChargeThresholdSettingsSupported) echo 'u 3' ;;
    *BAT0:ChargeEndThreshold) echo 'u 80' ;;
    *BAT0:ChargeStartThreshold) echo 'u 75' ;;
    *) echo 's ""' ;;
  esac
  exit 0
fi
if [[ $1 == "call" ]]; then
  # Simulate driver refusing the threshold write (sysfs remains at 100).
  exit 0
fi
EOF
cat > "$tmp/bin/upower" <<'EOF'
#!/bin/bash
if [[ $1 == "-e" ]]; then
  printf '/org/freedesktop/UPower/devices/battery_hidpp_battery_0\n/org/freedesktop/UPower/devices/battery_BAT0\n'
  exit 0
fi
if [[ $1 == "-i" && $2 == *hidpp* ]]; then
  cat <<'OUT'
  native-path:          hidpp_battery_0
  power supply:         no
  percentage:           42%
  state:                discharging
OUT
  exit 0
fi
cat <<'OUT'
  native-path:          BAT0
  power supply:         yes
  percentage:           78%
  state:                charging
  charge-threshold-supported: yes
  charge-threshold-enabled:   yes
  charge-start-threshold:     75%
  charge-end-threshold:       80%
OUT
EOF
cat > "$tmp/bin/omarchy-shell" <<'EOF'
#!/bin/bash
exit 0
EOF
chmod +x "$tmp/bin/"*

export PATH="$tmp/bin:$PATH"
export OMARCHY_POWER_SUPPLY_PATH="$tmp/sys"
export OMARCHY_BATTERY_STATE_DIR="$tmp/state"

echo "=== omarchy-battery-limit status (expect: off) ==="
omarchy-battery-limit status
echo "=== omarchy-battery-status --shell (expect: native_path=BAT0, limit_state=off) ==="
omarchy-battery-status --shell
echo "=== omarchy-battery-limit on under driver refusal (expect: non-zero exit) ==="
if omarchy-battery-limit on; then
  echo "BUG: exited 0 despite sysfs staying at 100"
else
  echo "OK: failed as expected"
fi
