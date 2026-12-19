#!/bin/bash
set -eu
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
export PATH="/app/bin:$PATH"
export OMARCHY_FIREWALL_RULES_ONLY=1 OMARCHY_DOCKER_ALLOWLIST=172.17.0.5:8080/tcp

init_simulator() {
  export ETC_UFW="$1/ufw" SIM_STATE="$1/state" SIM_KERNEL="$1/kernel"
  mkdir "$SIM_STATE" "$SIM_KERNEL"
  echo inactive > "$SIM_KERNEL/state"
}

# Probe the package by itself on a separate, inactive image.
echo "=== package preflight (inactive) ==="
cp -r /app/fixtures/sample "$work/probe"
init_simulator "$work/probe"
ufw-docker install || echo "preflight exited $?"

for scenario in upgrade failure; do
  echo "=== rules-only $scenario ==="
  cp -r /app/fixtures/sample "$work/$scenario"
  cd "$work/$scenario"
  init_simulator "$PWD"
  export TMPDIR="$PWD/tmp"
  export OMARCHY_FIREWALL_STAMP="$PWD/version"
  mkdir tmp
  if [[ $scenario == failure ]]; then touch state/fail-install; fi
  if omarchy-firewall-sync; then echo 'sync succeeded'; else echo "sync failed ($?)"; fi
  echo "version $(cat version), temporary files $(ls -A tmp)"
  for file in state/*.log ufw/{ufw.conf,user.rules,after.rules}; do
    echo "--- $file"
    cat "$file"
  done
  if [[ $scenario == upgrade ]]; then
    python3 - <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, "/app/lib")
from packet_sim import Packet, evaluate
for addr, port in [("172.17.0.5", 8080), ("172.17.0.6", 5432)]:
    packet = Packet("192.168.1.50", addr, "tcp", port, "eth0", "docker0")
    print(f"LAN -> {addr}:{port}/tcp", evaluate(Path("ufw"), packet))
PY
  fi
done
