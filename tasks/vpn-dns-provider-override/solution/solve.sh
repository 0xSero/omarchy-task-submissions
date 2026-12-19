#!/bin/bash
set -euo pipefail

cat <<'OMARCHY_DNS_EOF' >/app/omarchy/bin/omarchy-dns
#!/bin/bash

# omarchy:summary=Show or configure the system DNS provider
# omarchy:args=[Cloudflare|Google|AliDNS|DHCP|Custom]
# omarchy:examples=omarchy dns | omarchy dns Cloudflare | omarchy dns Custom

set -euo pipefail

# Whenever this runs as root — invoked directly through the passwordless
# sudoers rule, or re-execed by require_root below — sudo's secure_path decides
# where a bare helper resolves, and a dev link (etc/sudoers.d/omarchy-dev-path)
# prepends a user-writable checkout bin/ to it. Every helper this script calls
# by bare name (dirname, install, tee, rm, nmcli, systemctl, awk) is a system
# tool, never an omarchy-* command, so pin PATH to trusted system directories
# and keep root from resolving one out of that checkout. The unprivileged
# wrapper phase keeps the caller's PATH so it can still find sudo/pkexec.
if (( EUID == 0 )); then
  export PATH=/usr/local/sbin:/usr/local/bin:/usr/bin:/usr/sbin:/bin:/sbin
fi

# Earlier releases wrote a [global-dns] drop-in here; it overrode VPN DNS, so it
# is now only removed.
NM_DNS_CONF=/etc/NetworkManager/conf.d/20-omarchy-dns.conf

# NetworkManager runs every executable in dispatcher.d as root. Link the packaged
# path, never a dev checkout, for the same reason PACKAGED_PATH does below.
NM_DISPATCHER_LINK=/etc/NetworkManager/dispatcher.d/90-omarchy-dns
NM_DISPATCHER_TARGET=/usr/bin/omarchy-dns-dispatch

provider_from_arg() {
  case "${1:-}" in
  Cloudflare | cloudflare)
    echo "Cloudflare"
    ;;
  Google | google)
    echo "Google"
    ;;
  AliDNS | alidns)
    echo "AliDNS"
    ;;
  DHCP | dhcp)
    echo "DHCP"
    ;;
  Custom | custom)
    echo "Custom"
    ;;
  *)
    return 1
    ;;
  esac
}

# The path etc/sudoers.d/omarchy-dns names. The privileged half always runs from
# there rather than from whichever copy was invoked, so the rule matches even
# where $OMARCHY_PATH points at a checkout.
PACKAGED_PATH=/usr/bin/omarchy-dns

# True when sudo would run this exact command without stopping for a password.
# `sudo -l` on its own reports whether a command is permitted, which the blanket
# %wheel rule answers yes to for everything; the long listing prints the matched
# entry's tags, so !authenticate is the grant in etc/sudoers.d/omarchy-dns and
# nothing else. Listing runs nothing and, under -n, prompts for nothing, so a
# machine whose omarchy-settings predates that file falls through to polkit
# instead of dying on a password prompt it has no terminal to show.
sudo_grants_passwordless() {
  sudo -n -l -l "$PACKAGED_PATH" "$@" 2>/dev/null | grep -q '!authenticate'
}

require_root() {
  if (( EUID == 0 )); then
    return
  elif [[ -t 0 ]] || sudo_grants_passwordless "$@"; then
    # A terminal can carry sudo's own password prompt. Without one, sudo is
    # right only where the grant reaches; polkit can at least put a prompt on
    # screen, and offer to authenticate as someone else.
    exec sudo "$PACKAGED_PATH" "$@"
  else
    exec pkexec "$PACKAGED_PATH" "$@"
  fi
}

resolved_dns() {
  awk -F= '
    /^[[:space:]]*#/ { next }
    /^[[:space:]]*DNS[[:space:]]*=/ {
      value=$0
      sub(/^[^=]*=/, "", value)
      print value
      exit
    }
  ' /etc/systemd/resolved.conf 2>/dev/null || true
}

current_dns_provider() {
  local dns=""
  local compact=""

  dns=$(resolved_dns)

  compact=$(printf '%s' "$dns" | tr -d '[:space:],')

  if [[ -z $compact ]]; then
    echo "DHCP"
  elif [[ $dns == *"cloudflare-dns.com"* || $dns == *"1.1.1.1"* || $dns == *"2606:4700:4700::1111"* ]]; then
    echo "Cloudflare"
  elif [[ $dns == *"dns.google"* || $dns == *"8.8.8.8"* || $dns == *"2001:4860:4860::8888"* ]]; then
    echo "Google"
  elif [[ $dns == *"dns.alidns.com"* || $dns == *"223.5.5.5"* || $dns == *"2400:3200::1"* ]]; then
    echo "AliDNS"
  else
    echo "Custom"
  fi
}

normalize_servers() {
  printf '%s\n' "$*" | tr ',\t\n' ' ' | xargs | tr ' ' ','
}

split_dns_servers() {
  local servers="$1"
  local server clean
  ipv4_dns=""
  ipv6_dns=""

  for server in ${servers//,/ }; do
    clean=${server#dns+tls://}
    clean=${clean#dns+udp://}
    clean=${clean%%#*}
    clean=${clean#[}
    clean=${clean%]}

    [[ -n $clean ]] || continue
    if [[ $clean == *:* ]]; then
      ipv6_dns+="${ipv6_dns:+ }$clean"
    else
      ipv4_dns+="${ipv4_dns:+ }$clean"
    fi
  done
}

# Profiles that carry the machine's own uplink. Bridges, bonds, VLANs and teams
# are uplinks too; the Ethernet ports under them are skipped by controller.
# VPN, tun and WireGuard keep the DNS they push.
networkmanager_dns_connection() {
  case "$1" in
    802-11-wireless|802-3-ethernet|bridge|bond|vlan|team) return 0 ;;
    *) return 1 ;;
  esac
}

# The fields that decide whether and how a profile can carry DNS servers. A
# bridge or bond port has no IP settings, so nmcli prints only its type and
# controller; read the result with read_profile_dns_settings, not by position.
profile_dns_info() {
  local info external

  external=$(connection_external "$1") || return 1
  info=$(nmcli --escape no -g connection.type,connection.controller,ipv4.method,ipv4.ignore-auto-dns,ipv6.method,ipv6.ignore-auto-dns,ipv4.dns,ipv6.dns connection show "$1") || return 1
  printf '%s\n%s\n' "$external" "$info"
}

# Generated external connections describe devices owned by other software.
# Modifying one saves it as an autoconnecting NetworkManager profile.
connection_external() {
  local paths path flags

  paths=$(nmcli -g GENERAL.DBUS-PATH connection show "$1") || return 1
  while read -r path; do
    [[ -n $path ]] || continue
    flags=$(busctl --system get-property org.freedesktop.NetworkManager "$path" org.freedesktop.NetworkManager.Connection.Active StateFlags) || return 1
    if (( ${flags#u } & 0x80 )); then
      echo yes
      return 0
    fi
  done <<<"$paths"
  echo no
}

ipv6_dns_matches() {
  [[ $1 == "${2// /,}" ]] || python3 -I - "$1" "$2" <<'PYTHON'
import sys
from ipaddress import IPv6Address

# NetworkManager prints addresses in canonical form. Custom DNS need not use it.
try:
    saved = [IPv6Address(address) for address in sys.argv[1].replace(",", " ").split()]
    selected = [IPv6Address(address) for address in sys.argv[2].split()]
except ValueError:
    sys.exit(1)
sys.exit(saved != selected)
PYTHON
}

# From <info> (profile_dns_info's output), fill profile_dns_settings with the
# nmcli settings that pin <ipv4> <ipv6>, and set profile_dns_pinned=yes when the
# profile already uses the selected servers on every family it can carry. Returns 1
# when the profile takes no DNS of its own: not an uplink type, a bridge, bond
# or team port (its controller carries its IP settings), a hotspot (ipv4.method
# shared hands clients the host's resolver; the uplink is another profile), or
# no family that accepts servers. nmcli rejects ipvN.dns for a method that
# takes no DNS (IPv6 disabled, say) and fails the whole modify, so only those
# families are set.
read_profile_dns_settings() {
  local info="$1" ipv4_dns="$2" ipv6_dns="$3"
  local fields=()

  profile_dns_settings=()
  profile_dns_pinned=yes

  mapfile -t fields <<<"$info"
  [[ ${fields[0]} == "no" ]] || return 1
  networkmanager_dns_connection "${fields[1]:-}" || return 1
  [[ -z ${fields[2]:-} ]] || return 1
  [[ ${fields[3]:-} != "shared" ]] || return 1

  case "${fields[3]:-}" in
    link-local|disabled) ;;
    *)
      profile_dns_settings+=(ipv4.ignore-auto-dns yes ipv4.dns "$ipv4_dns")
      [[ ${fields[4]:-} == "yes" && ${fields[7]:-} == "${ipv4_dns// /,}" ]] || profile_dns_pinned=no
      ;;
  esac
  case "${fields[5]:-}" in
    link-local|ignore|disabled) ;;
    *)
      profile_dns_settings+=(ipv6.ignore-auto-dns yes ipv6.dns "$ipv6_dns")
      if [[ $profile_dns_pinned == "yes" ]] &&
        { [[ ${fields[6]:-} != "yes" ]] || ! ipv6_dns_matches "${fields[8]:-}" "$ipv6_dns"; }; then
        profile_dns_pinned=no
      fi
      ;;
  esac
  (( ${#profile_dns_settings[@]} > 0 ))
}

# A profile nmcli still rejects is reported and skipped, so one bad profile
# does not stop the rest, resolved.conf, or the reloads.
dns_change_failed=false

set_connection_dns() {
  local uuid type info
  local ipv4_dns="${1:-}"
  local ipv6_dns="${2:-}"

  while IFS=: read -r uuid type; do
    [[ -n $uuid ]] || continue
    networkmanager_dns_connection "$type" || continue
    if ! info=$(profile_dns_info "$uuid"); then
      echo "omarchy-dns: could not read $uuid" >&2
      dns_change_failed=true
      continue
    fi
    read_profile_dns_settings "$info" "$ipv4_dns" "$ipv6_dns" || continue

    if ! nmcli connection modify "$uuid" "${profile_dns_settings[@]}" >/dev/null; then
      echo "omarchy-dns: could not set DNS on $uuid" >&2
      dns_change_failed=true
    fi
  done < <(nmcli -t -f UUID,TYPE connection show)
}

clear_connection_dns() {
  local uuid type controller external

  while IFS=: read -r uuid type; do
    [[ -n $uuid ]] || continue
    networkmanager_dns_connection "$type" || continue
    if ! external=$(connection_external "$uuid"); then
      echo "omarchy-dns: could not read $uuid" >&2
      dns_change_failed=true
      continue
    fi
    [[ $external == "no" ]] || continue
    # Bridge/bond/team ports inherit IP settings from their controller.
    if ! controller=$(nmcli -g connection.controller connection show "$uuid"); then
      echo "omarchy-dns: could not read $uuid" >&2
      dns_change_failed=true
      continue
    fi
    [[ -z $controller ]] || continue

    if ! nmcli connection modify "$uuid" \
      ipv4.ignore-auto-dns no \
      ipv4.dns "" \
      ipv6.ignore-auto-dns no \
      ipv6.dns "" \
      >/dev/null; then
      echo "omarchy-dns: could not reset DNS on $uuid" >&2
      dns_change_failed=true
    fi
  done < <(nmcli -t -f UUID,TYPE connection show)
}

# Provider changes and the dispatcher hook both read resolved.conf and write
# profiles; serialize them so a hook can't pin servers a switch just replaced.
lock_dns_changes() {
  install -d -m 0755 /run/lock
  exec {dns_lock_fd}>/run/lock/omarchy-dns.lock
  flock -x "$dns_lock_fd"
}

# NetworkManager's dispatcher hook calls this as a profile comes up. Profiles
# created after the provider was chosen still take DHCP DNS, so pin the provider
# on uplink ones; VPNs keep the DNS they push.
pin_connection() {
  local uuid="$1" device="$2" dns info

  dns=$(resolved_dns)
  [[ -n $uuid && -n ${dns//[[:space:]]/} ]] || return 0

  # Read outside a condition, so an nmcli error fails the pin rather than
  # reading as an empty, skippable profile.
  info=$(profile_dns_info "$uuid")
  split_dns_servers "$dns"
  read_profile_dns_settings "$info" "$ipv4_dns" "$ipv6_dns" || return 0
  [[ $profile_dns_pinned == "no" ]] || return 0

  nmcli connection modify "$uuid" "${profile_dns_settings[@]}" >/dev/null
  if [[ -n $device ]]; then
    nmcli device reapply "$device" >/dev/null 2>&1 || true
  fi
}

reapply_active_dns_connections() {
  local device type state

  while IFS=: read -r device type state; do
    [[ -n $device && $state == connected ]] || continue
    case "$type" in
      wifi|ethernet|bridge|bond|vlan|team)
        nmcli device reapply "$device" >/dev/null 2>&1 || true
        ;;
    esac
  done < <(nmcli -t -f DEVICE,TYPE,STATE device status)
}

reload_dns_stack() {
  if systemctl is-active --quiet NetworkManager.service 2>/dev/null; then
    # Load the updated NetworkManager config first, then reapply the active
    # profiles. A single conf,dns-full reload here pushes the old active DNS
    # settings, making the shell toggle appear one selection behind.
    nmcli general reload conf >/dev/null 2>&1 || systemctl reload NetworkManager.service 2>/dev/null || true
    reapply_active_dns_connections
  fi

  systemctl reload systemd-resolved.service 2>/dev/null || systemctl restart systemd-resolved.service

  if systemctl is-active --quiet NetworkManager.service 2>/dev/null; then
    # A resolved reload/restart can leave per-link DNS stale or empty; ask
    # NetworkManager to publish DNS after resolved has reread its config.
    nmcli general reload dns-full >/dev/null 2>&1 || true
  fi
}

usage() {
  echo "Usage: omarchy-dns [Cloudflare|Google|AliDNS|DHCP|Custom]" >&2
}

if (( $# == 0 )); then
  current_dns_provider
  exit 0
fi

if [[ $1 == "--pin-connection" ]]; then
  require_root "$@"
  lock_dns_changes
  pin_connection "${2:-}" "${3:-}"
  exit 0
fi

if (( $# > 1 )); then
  usage
  exit 1
fi

if ! provider=$(provider_from_arg "$1"); then
  usage
  exit 1
fi

if (( EUID != 0 )) && [[ $provider == "Custom" ]]; then
  echo "Configuring custom DNS servers..."
  echo ""
fi

require_root "$provider"

# Ask for Custom servers before taking the lock: a prompt left open must not
# hold up other provider changes or the dispatcher hook.
if [[ $provider == "Custom" ]]; then
  echo "Enter your DNS servers (space-separated, e.g. '192.168.1.1 1.1.1.1'):"
  if ! read -r dns_servers; then
    dns_servers=""
  fi

  dns_servers=$(normalize_servers "$dns_servers")
  if [[ -z $dns_servers ]]; then
    echo "Error: No DNS servers provided." >&2
    exit 1
  fi
fi

lock_dns_changes

rm -f "$NM_DNS_CONF"
install -d -m 0755 "$(dirname "$NM_DISPATCHER_LINK")"
ln -sfn "$NM_DISPATCHER_TARGET" "$NM_DISPATCHER_LINK"

case "$provider" in
Cloudflare)
  tee /etc/systemd/resolved.conf >/dev/null <<'EOF'
[Resolve]
DNS=1.1.1.1#cloudflare-dns.com 1.0.0.1#cloudflare-dns.com 2606:4700:4700::1111#cloudflare-dns.com 2606:4700:4700::1001#cloudflare-dns.com
FallbackDNS=9.9.9.9#dns.quad9.net 149.112.112.112#dns.quad9.net 2620:fe::fe#dns.quad9.net 2620:fe::9#dns.quad9.net
DNSOverTLS=opportunistic
EOF
  set_connection_dns "1.1.1.1 1.0.0.1" "2606:4700:4700::1111 2606:4700:4700::1001"
  ;;

Google)
  tee /etc/systemd/resolved.conf >/dev/null <<'EOF'
[Resolve]
DNS=8.8.8.8#dns.google 8.8.4.4#dns.google 2001:4860:4860::8888#dns.google 2001:4860:4860::8844#dns.google
FallbackDNS=9.9.9.9#dns.quad9.net 149.112.112.112#dns.quad9.net 2620:fe::fe#dns.quad9.net 2620:fe::9#dns.quad9.net
DNSOverTLS=opportunistic
EOF
  set_connection_dns "8.8.8.8 8.8.4.4" "2001:4860:4860::8888 2001:4860:4860::8844"
  ;;

AliDNS)
  # Alibaba's resolver, which mainland China reaches where foreign ones are
  # blocked or slow, with Tencent's DNSPod rather than Quad9 to fall back to.
  tee /etc/systemd/resolved.conf >/dev/null <<'EOF'
[Resolve]
DNS=223.5.5.5#dns.alidns.com 223.6.6.6#dns.alidns.com 2400:3200::1#dns.alidns.com 2400:3200:baba::1#dns.alidns.com
FallbackDNS=119.29.29.29#dot.pub 1.12.12.12#dot.pub
DNSOverTLS=opportunistic
EOF
  set_connection_dns "223.5.5.5 223.6.6.6" "2400:3200::1 2400:3200:baba::1"
  ;;

DHCP)
  tee /etc/systemd/resolved.conf >/dev/null <<'EOF'
[Resolve]
DNSOverTLS=no
EOF
  clear_connection_dns
  ;;

Custom)
  split_dns_servers "$dns_servers"
  # omarchy:heredoc-expands paths=none -- $dns_servers is a normalized,
  # single-line DNS server list; the //,/ turns its comma separators into the
  # spaces resolved.conf wants. It is written as data, not a path or command.
  tee /etc/systemd/resolved.conf >/dev/null <<EOF
[Resolve]
DNS=${dns_servers//,/ }
FallbackDNS=9.9.9.9#dns.quad9.net 149.112.112.112#dns.quad9.net 2620:fe::fe#dns.quad9.net 2620:fe::9#dns.quad9.net
EOF
  set_connection_dns "$ipv4_dns" "$ipv6_dns"
  ;;
esac

reload_dns_stack

if [[ $dns_change_failed == "true" ]]; then
  echo "Could not update DNS on every profile; the profiles listed above keep their previous DNS." >&2
  exit 1
fi
OMARCHY_DNS_EOF

cat <<'OMARCHY_DISPATCH_EOF' >/app/omarchy/bin/omarchy-dns-dispatch
#!/bin/bash

# omarchy:summary=NetworkManager dispatcher hook that pins the DNS provider on new Wi-Fi and Ethernet profiles
# omarchy:args=<interface> <action>
# omarchy:hidden=true

if [[ ${2:-} == "up" && -n ${CONNECTION_UUID:-} ]]; then
  exec /usr/bin/omarchy-dns --pin-connection "$CONNECTION_UUID" "${DEVICE_IFACE:-}"
fi
OMARCHY_DISPATCH_EOF

cat <<'OMARCHY_CAPTIVE_EOF' >/app/omarchy/bin/omarchy-network-captive-dns
#!/usr/bin/python3

# omarchy:summary=Fall back transiently to DHCP DNS when pinned DNS is blocked behind a captive portal
# omarchy:group=network
# omarchy:args=<interface> <action>
# omarchy:hidden=true

import fcntl
import ipaddress
import os
import re
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

RESOLVED_CONF = Path(os.environ.get("OMARCHY_RESOLVED_CONF", "/etc/systemd/resolved.conf"))
STATE_DIR = Path(os.environ.get("OMARCHY_CAPTIVE_DNS_STATE", "/run/omarchy-captive-dns"))
PROBE_HOST = "ping.omacom.io"
VALID_IFACE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
VALID_DOMAIN = re.compile(r"^~?[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?$")
RECOVERY_BACKOFF = (5, 15, 30)
RECOVERY_POLL_INTERVAL = 60


def valid_iface(name: str) -> bool:
  return bool(name and VALID_IFACE.match(name))


def parse_valid_ips(tokens) -> list[str]:
  result: list[str] = []
  seen: set[str] = set()
  for raw in tokens:
    token = raw.strip()
    if not token or token.startswith("-"):
      continue
    for prefix in ("dns+tls://", "dns+udp://"):
      if token.startswith(prefix):
        token = token[len(prefix):]
    token = token.split("#", 1)[0].strip("[]")
    try:
      addr = str(ipaddress.ip_address(token))
    except ValueError:
      continue
    if addr not in seen:
      seen.add(addr)
      result.append(addr)
  return result


def parse_valid_domains(tokens) -> list[str]:
  result: list[str] = []
  seen: set[str] = set()
  for raw in tokens:
    token = raw.strip().rstrip(".")
    if not token or token == "~" or ".." in token or not VALID_DOMAIN.match(token):
      continue
    if token not in seen:
      seen.add(token)
      result.append(token)
  return result


def read_pinned_servers(conf: Path | None = None) -> list[str]:
  """Return the provider servers omarchy-dns wrote to resolved.conf; none under DHCP."""
  path = conf if conf is not None else RESOLVED_CONF
  if not path.is_file():
    return []
  tokens: list[str] = []
  in_resolve = False
  for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
    line = raw.strip()
    if not line or line.startswith(("#", ";")):
      continue
    if line.startswith("["):
      in_resolve = line == "[Resolve]"
      continue
    if in_resolve and "=" in line:
      key, value = line.split("=", 1)
      if key.strip() == "DNS":
        # Like systemd, add each DNS= line to the list and reset it on an empty one.
        tokens = tokens + value.split() if value.strip() else []
  return parse_valid_ips(tokens)


def build_dns_query(host: str, txid: int = 0x51A7) -> bytes:
  header = struct.pack("!HHHHHH", txid, 0x0100, 1, 0, 0, 0)
  qname = b"".join(bytes([len(p)]) + p.encode("ascii") for p in host.rstrip(".").split(".")) + b"\x00"
  return header + qname + struct.pack("!HH", 1, 1)


def dns_response_ok(query: bytes, resp: bytes) -> bool:
  if len(resp) < 12 or resp[:2] != query[:2]:
    return False
  qr = resp[2] & 0x80
  rcode = resp[3] & 0x0F
  ancount = struct.unpack("!H", resp[6:8])[0]
  return bool(qr and rcode == 0 and ancount > 0)


def probe_pinned_servers(servers: list[str], dev: str | None = None, timeout: float = 2.0) -> bool:
  """Send a direct UDP DNS query to configured pinned servers (bound to dev when root)."""
  query = build_dns_query(PROBE_HOST)
  for server in servers:
    try:
      ip = ipaddress.ip_address(server)
    except ValueError:
      continue
    family = socket.AF_INET6 if ip.version == 6 else socket.AF_INET
    try:
      with socket.socket(family, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        if dev and valid_iface(dev) and hasattr(socket, "SO_BINDTODEVICE"):
          try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, (dev + "\0").encode("ascii"))
          except PermissionError:
            pass
        sock.connect((server, 53))
        sock.send(query)
        resp = sock.recv(512)
        if dns_response_ok(query, resp):
          return True
    except OSError:
      continue
  return False


def run_cmd(argv: list[str], check: bool = False) -> subprocess.CompletedProcess:
  env = os.environ.copy()
  env["LC_ALL"] = "C"
  return subprocess.run(argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env, check=check)


def spawn_detached(argv: list[str]) -> None:
  env = os.environ.copy()
  env["LC_ALL"] = "C"
  subprocess.Popen(
    argv,
    stdin=subprocess.DEVNULL,
    stdout=subprocess.DEVNULL,
    stderr=subprocess.DEVNULL,
    env=env,
    start_new_session=True,
  )


def resolved_active() -> bool:
  return run_cmd(["systemctl", "is-active", "--quiet", "systemd-resolved.service"]).returncode == 0


def device_connectivities() -> dict[str, tuple[str, str, str, str]]:
  """Return {dev: (kind, state, ip4_conn, ip6_conn)} for Wi-Fi and Ethernet links."""
  status = run_cmd([
    "nmcli",
    "-t",
    "-f",
    "DEVICE,TYPE,STATE,IP4-CONNECTIVITY,IP6-CONNECTIVITY",
    "device",
    "status",
  ])
  if status.returncode != 0:
    return {}
  devices: dict[str, tuple[str, str, str, str]] = {}
  for line in status.stdout.splitlines():
    parts = line.split(":")
    if len(parts) < 5:
      continue
    dev, kind, state = parts[0], parts[1], parts[2]
    ip4_conn, ip6_conn = parts[3].strip().lower(), parts[4].strip().lower()
    if kind in ("wifi", "ethernet") and valid_iface(dev):
      devices[dev] = (kind, state, ip4_conn, ip6_conn)
  return devices


def link_needs_fallback(ip4_conn: str, ip6_conn: str) -> bool:
  if ip4_conn == "full" or ip6_conn == "full":
    return False
  return ip4_conn in ("limited", "portal") or ip6_conn in ("limited", "portal")


def link_is_full(ip4_conn: str, ip6_conn: str) -> bool:
  return ip4_conn == "full" or ip6_conn == "full"


def connected_links_with_dhcp_dns() -> list[tuple[str, list[str], list[str]]]:
  links: list[tuple[str, list[str], list[str]]] = []
  for dev, (_kind, state, ip4_conn, ip6_conn) in device_connectivities().items():
    if state != "connected" or not link_needs_fallback(ip4_conn, ip6_conn):
      continue
    info = run_cmd([
      "nmcli",
      "-e",
      "no",
      "-t",
      "-f",
      "IP4.GATEWAY,IP6.GATEWAY,IP4.DOMAIN,IP6.DOMAIN,DHCP4.OPTION,DHCP6.OPTION",
      "device",
      "show",
      dev,
    ]).stdout
    has_gw = False
    dns_tokens: list[str] = []
    domain_tokens: list[str] = []
    for raw in info.splitlines():
      if ":" not in raw:
        continue
      field, value = raw.split(":", 1)
      value = value.strip()
      if field.startswith(("IP4.GATEWAY", "IP6.GATEWAY")):
        if value not in ("", "--", "0.0.0.0", "::"):
          has_gw = True
      elif field.startswith(("IP4.DOMAIN", "IP6.DOMAIN")):
        if value and value != "--":
          domain_tokens.extend(value.split())
      elif field.startswith(("DHCP4.OPTION", "DHCP6.OPTION")) and " = " in value:
        key, right = value.split(" = ", 1)
        key = key.strip()
        if key in ("domain_name_servers", "dhcp6_name_servers"):
          dns_tokens.extend(right.split())
        elif key in ("domain_name", "domain_search", "dhcp6_domain_search"):
          domain_tokens.extend(right.split())
    if not has_gw:
      continue
    servers = parse_valid_ips(dns_tokens)
    if servers:
      links.append((dev, servers, parse_valid_domains(domain_tokens)))
  return links


def apply_dhcp_dns(dev: str, servers: list[str], domains: list[str] | None = None) -> bool:
  domain_args = [*(domains or []), "~."]
  steps = [
    ["resolvectl", "dns", "--", dev, *servers],
    ["resolvectl", "domain", "--", dev, *domain_args],
    ["resolvectl", "dnsovertls", "--", dev, "no"],
    ["resolvectl", "default-route", "--", dev, "yes"],
    ["resolvectl", "flush-caches"],
  ]
  for argv in steps:
    if run_cmd(argv).returncode != 0:
      run_cmd(["resolvectl", "revert", "--", dev])
      return False
  return True


def revert_and_reload(devs: list[str]) -> None:
  for dev in devs:
    if valid_iface(dev):
      run_cmd(["resolvectl", "revert", "--", dev])
      marker = STATE_DIR / dev
      if marker.exists():
        marker.unlink(missing_ok=True)
  if devs:
    run_cmd(["resolvectl", "flush-caches"])
    spawn_detached(["nmcli", "general", "reload", "dns-full"])


def fallback_active_links(servers: list[str]) -> None:
  changed = False
  for dev, dhcp_dns, domains in connected_links_with_dhcp_dns():
    if probe_pinned_servers(servers, dev=dev):
      continue
    if apply_dhcp_dns(dev, dhcp_dns, domains):
      STATE_DIR.mkdir(mode=0o755, parents=True, exist_ok=True)
      marker = STATE_DIR / dev
      payload = " ".join(dhcp_dns) + "\n"
      if not marker.is_file() or marker.read_text(encoding="utf-8", errors="replace") != payload:
        marker.write_text(payload, encoding="utf-8")
        changed = True
  if changed:
    spawn_detached(["nmcli", "networking", "connectivity", "check"])


def spawn_recovery() -> None:
  spawn_detached([sys.executable, str(Path(__file__).resolve()), "", "recover"])


def full_or_stale_markers(markers: list[str], assume_full: bool = False) -> tuple[list[str], list[str]]:
  """Split markers into (disconnected_stale, full_links) using per-device connectivity."""
  conns = device_connectivities()
  if not conns:
    if assume_full or current_connectivity() == "full":
      return ([], list(markers))
    return ([], [])
  stale: list[str] = []
  full: list[str] = []
  for dev in markers:
    entry = conns.get(dev)
    if entry is None or entry[1] != "connected":
      stale.append(dev)
    elif link_is_full(entry[2], entry[3]):
      full.append(dev)
  return (stale, full)


def reconcile_full_markers(pinned: list[str], assume_full: bool = False) -> bool:
  """Revert disconnected or recovered full links. Returns True if any full link still awaits recovery."""
  markers = active_markers()
  if not markers:
    return False
  if not pinned:
    revert_and_reload(markers)
    return False
  stale, full = full_or_stale_markers(markers, assume_full=assume_full)
  to_revert = list(stale)
  still_blocked = False
  for dev in full:
    if probe_pinned_servers(pinned, dev=dev):
      to_revert.append(dev)
    else:
      still_blocked = True
  if to_revert:
    revert_and_reload(to_revert)
  return still_blocked


def recover_pinned_dns(
  backoff: tuple[float, ...] = RECOVERY_BACKOFF,
  poll_interval: float | None = RECOVERY_POLL_INTERVAL,
) -> int:
  if not STATE_DIR.is_dir() or not active_markers():
    return 0
  lock_path = STATE_DIR / ".recover.lock"
  try:
    with lock_path.open("a", encoding="utf-8") as lock_file:
      try:
        fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
      except BlockingIOError:
        return 0
      step = 0
      while True:
        if step < len(backoff):
          delay = backoff[step]
          step += 1
        elif poll_interval is None:
          return 0
        else:
          delay = poll_interval
        time.sleep(delay)
        if not resolved_active():
          return 0
        if not active_markers():
          return 0
        pinned = read_pinned_servers()
        if not reconcile_full_markers(pinned):
          return 0
  except OSError:
    return 0


def current_connectivity() -> str:
  return run_cmd(["nmcli", "networking", "connectivity"]).stdout.strip().lower()


def active_markers() -> list[str]:
  if not STATE_DIR.is_dir():
    return []
  return sorted(p.name for p in STATE_DIR.iterdir() if p.is_file() and valid_iface(p.name))


def main(argv: list[str]) -> int:
  iface = argv[1] if len(argv) > 1 else ""
  action = argv[2] if len(argv) > 2 else ""

  if not resolved_active():
    return 0

  if action == "recover":
    return recover_pinned_dns()

  if action == "down":
    if valid_iface(iface) and (STATE_DIR / iface).is_file():
      revert_and_reload([iface])
    return 0

  pinned = read_pinned_servers()

  if action == "dns-change":
    if not pinned:
      markers = active_markers()
      if markers:
        revert_and_reload(markers)
      return 0
    if reconcile_full_markers(pinned):
      spawn_recovery()
    fallback_active_links(pinned)
    return 0

  if action == "connectivity-change":
    state = os.environ.get("CONNECTIVITY_STATE", "")
    if not pinned:
      markers = active_markers()
      if markers:
        revert_and_reload(markers)
      return 0
    if reconcile_full_markers(pinned, assume_full=(state == "FULL")):
      spawn_recovery()
    if state in ("LIMITED", "PORTAL"):
      fallback_active_links(pinned)
    return 0

  return 0


if __name__ == "__main__":
  sys.exit(main(sys.argv))
OMARCHY_CAPTIVE_EOF

chmod 0755 /app/omarchy/bin/omarchy-dns /app/omarchy/bin/omarchy-dns-dispatch /app/omarchy/bin/omarchy-network-captive-dns
bash -n /app/omarchy/bin/omarchy-dns
bash -n /app/omarchy/bin/omarchy-dns-dispatch
python3 -m py_compile /app/omarchy/bin/omarchy-network-captive-dns
