Selecting Cloudflare, Google, AliDNS, or Custom in `omarchy-dns` writes
`/etc/NetworkManager/conf.d/20-omarchy-dns.conf` with a `[global-dns]` block.
Because NetworkManager's `[global-dns]` overrides the DNS of every connection—
including OpenVPN and WireGuard VPNs—resolvers pushed by a VPN never take
effect and internal VPN hostnames return `NXDOMAIN`.

Fix all three files (all three are collected for checking):

- `/app/omarchy/bin/omarchy-dns`
- `/app/omarchy/bin/omarchy-dns-dispatch`
- `/app/omarchy/bin/omarchy-network-captive-dns`

Environment notes:

- `/app/omarchy/bin/omarchy-dns` and `/app/omarchy/bin/omarchy-network-captive-dns`
  are the stock pre-fix Omarchy scripts. `/usr/bin/omarchy-dns` and
  `/usr/bin/omarchy-dns-dispatch` are symlinked to `/app/omarchy/bin/...`.
- `nmcli`, `busctl`, and `systemctl` are stateful offline stand-ins under
  `/usr/local/bin/`. Like real NetworkManager, the `nmcli` stand-in rejects
  `ipv4.dns` / `ipv6.dns` modifications on an IP family whose method is
  `disabled`, `ignore`, or `link-local`.

What must change:

- **`/app/omarchy/bin/omarchy-dns`**:
  - Stop writing `/etc/NetworkManager/conf.d/20-omarchy-dns.conf` and remove it
    when changing DNS providers (so `[global-dns]` never overrides VPN DNS).
  - Read the active provider from `/etc/systemd/resolved.conf` (no longer from
    `20-omarchy-dns.conf`).
  - Install the dispatcher symlink
    `/etc/NetworkManager/dispatcher.d/90-omarchy-dns` ->
    `/usr/bin/omarchy-dns-dispatch`.
  - Pin the chosen provider's IPv4/IPv6 DNS servers per profile via `nmcli
    connection modify` **only** on eligible uplink profiles (`802-11-wireless`,
    `802-3-ethernet`, `bridge`, `bond`, `vlan`, `team`) that are:
    - Not externally managed (`StateFlags & 0x80 == 0` via `busctl`)
    - Not a bridge/bond/team port (`connection.controller` empty)
    - Not a hotspot (`ipv4.method != shared`)
    - Only setting `ipv4.ignore-auto-dns yes ipv4.dns ...` when `ipv4.method`
      is not `disabled`/`link-local`, and `ipv6.ignore-auto-dns yes ipv6.dns ...`
      when `ipv6.method` is not `disabled`/`ignore`/`link-local`.
  - Never modify `vpn`, `wireguard`, or `tun` profiles.
  - On `DHCP`, clear `ipv4.dns`/`ipv6.dns` and `ignore-auto-dns no` on eligible
    non-external, non-port uplink profiles while leaving VPNs untouched.
  - Support `omarchy-dns --pin-connection <uuid> [device]` (serialized with a
    lock) to pin a newly activated uplink profile to the provider currently in
    `/etc/systemd/resolved.conf` and reapply `<device>`, skipping modification
    when the profile is already pinned to those servers (handling IPv6
    canonical equivalence).
  - If modifying one profile fails, log an error, still update the remaining
    profiles, write `/etc/systemd/resolved.conf`, reload the DNS stack, and
    exit `1`.
- **`/app/omarchy/bin/omarchy-dns-dispatch`**:
  - On NetworkManager dispatcher action `up` (`$2 == "up"`) with non-empty
    `CONNECTION_UUID`, invoke `/usr/bin/omarchy-dns --pin-connection
    "$CONNECTION_UUID" "${DEVICE_IFACE:-}"`. Ignore other actions (like `down`).
- **`/app/omarchy/bin/omarchy-network-captive-dns`**:
  - Update `read_pinned_servers()` to read the provider's `DNS=` servers from
    `${OMARCHY_RESOLVED_CONF:-/etc/systemd/resolved.conf}` (`[Resolve]`
    section, stripping any `#hostname` DoT suffix) instead of
    `20-omarchy-dns.conf`, returning `[]` under `DHCP`.
