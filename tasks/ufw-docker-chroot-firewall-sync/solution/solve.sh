#!/bin/bash
set -eu
cat > /app/bin/omarchy-firewall-sync <<'SYNC'
#!/bin/bash
set -euo pipefail
[[ -x /app/bin/ufw ]] || exit 1
export PATH="/app/bin:$PATH"
FIREWALL_RULES_VERSION="2"
FIREWALL_STAMP="${OMARCHY_FIREWALL_STAMP:-/var/lib/omarchy/firewall-rules-version}"

install_rules() (
  local work target="$ETC_UFW"
  work=$(mktemp -d)
  trap 'rm -rf "$work"' EXIT
  cat > "$work/ufw" <<'SH'
#!/bin/bash
if [[ ${1:-} == status ]]; then
  echo 'Status: active'
  exit 0
fi
exec /app/bin/ufw "$@"
SH
  # The package resets PATH. Only this copy can see the preflight shim.
  sed 's|^PATH="|PATH="$shim_dir:|' "$(command -v ufw-docker)" > "$work/ufw-docker"
  chmod 755 "$work/ufw" "$work/ufw-docker"

  # Stage the package and UFW writes offline, even on an enabled upgrade.
  cp "$target/after.rules" "$work/after.rules"
  echo ENABLED=no > "$work/ufw.conf"
  export ETC_UFW="$work"
  shim_dir="$work" "$work/ufw-docker" install
  ufw default deny incoming
  ufw default allow outgoing
  ufw allow 53317/udp
  ufw allow 53317/tcp
  ufw allow in proto udp from 172.16.0.0/12 to 172.17.0.1 port 53 comment 'allow-docker-dns'
  ufw allow in proto udp from 192.168.0.0/16 to 172.17.0.1 port 53 comment 'allow-docker-dns'

  # Keep unrelated input rules and replace all copies of our four exceptions.
  awk 'NR == FNR {policy[$0] = 1; next} !($0 in policy)' \
    "$work/user.rules" "$target/user.rules" > "$work/merged"
  cat "$work/user.rules" >> "$work/merged"
  cp "$work/merged" "$target/user.rules"
  cp "$work"/{incoming,outgoing,after.rules} "$target/"
)

if [[ ! -f $FIREWALL_STAMP || $(<"$FIREWALL_STAMP") != "$FIREWALL_RULES_VERSION" ]]; then
  install_rules
  mkdir -p "$(dirname "$FIREWALL_STAMP")"
  printf '%s\n' "$FIREWALL_RULES_VERSION" > "$FIREWALL_STAMP"
fi

if [[ ${OMARCHY_FIREWALL_RULES_ONLY:-0} != 1 ]]; then
  if grep -qx ENABLED=no "$ETC_UFW/ufw.conf"; then
    sed -i 's/^ENABLED=no$/ENABLED=yes/' "$ETC_UFW/ufw.conf"
  fi
  systemctl enable ufw
fi
SYNC
chmod +x /app/bin/omarchy-firewall-sync

cat > /app/lib/docker_firewall.py <<'PY'
"""Install the Docker forwarding table."""
import os
from pathlib import Path

BEGIN = "# BEGIN UFW AND DOCKER"
END = "# END UFW AND DOCKER"


def services():
    for item in os.environ.get("OMARCHY_DOCKER_ALLOWLIST", "").split():
        address, service = item.split(":")
        port, proto = service.split("/")
        yield address, int(port), proto


def docker_block():
    rules = [
        BEGIN, "*filter", ":DOCKER-USER - [0:0]",
        "-A DOCKER-USER -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN",
        "-A DOCKER-USER -i docker0 -j RETURN",
        "-A DOCKER-USER -i br-+ -j RETURN",
    ]
    for address, port, proto in services():
        rules.append(f"-A DOCKER-USER -d {address} -p {proto} --dport {port} -j RETURN")
    rules += [
        "-A DOCKER-USER -o docker0 -j DROP",
        "-A DOCKER-USER -o br-+ -j DROP",
        "-A DOCKER-USER -j RETURN",
        "COMMIT", END,
    ]
    return "\n".join(rules) + "\n"


def install(path):
    lines = path.read_bytes().splitlines(keepends=True)
    block = docker_block().encode()
    for i, line in enumerate(lines):
        if line.rstrip(b"\r\n") == BEGIN.encode():
            end = next(j for j in range(i + 1, len(lines)) if lines[j].rstrip(b"\r\n") == END.encode())
            lines[i:end + 1] = [block]
            break
    else:
        if lines and not lines[-1].endswith(b"\n"):
            lines.append(b"\n")
        lines.append(block)
    path.write_bytes(b"".join(lines))


if __name__ == "__main__":
    install(Path(os.environ["ETC_UFW"]) / "after.rules")
PY
