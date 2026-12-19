Remote WireGuard peers fail to connect behind carrier and home NATs, packet
inspection logs corrupt peer ports, and the privileged sync helper drops
tunnels while accepting unsafe peer configs.

Work inside `/app/wg_punch.py`, `/app/ops-sync`, and
`/etc/ufw/user.rules.mock`. Mock WireGuard binaries sit in `/app/bin/wg` and
`/app/bin/wg-quick`. Everything runs offline with loopback sockets and requires
no root network capabilities.

Make all of the following hold.

- In `/app/wg_punch.py`:
  - `parse_stun_binding_response(packet, expected_txid)` decodes RFC 5389 IPv4
    Binding Success responses containing `XOR-MAPPED-ADDRESS` or
    `MAPPED-ADDRESS` (preferring `XOR-MAPPED-ADDRESS`), validates header fields
    and attribute alignment, ignores well-formed IPv6 address attributes when
    an IPv4 address attribute is present, and returns `(ip_str, port)`. Reject
    malformed, truncated, mismatched, or IPv4-less responses with `ValueError`.
  - `udp_checksum_ipv4(src_ip, dst_ip, src_port, dst_port, payload)` returns
    the RFC 768 16-bit UDP checksum over IPv4 for even and odd payloads,
    following the zero-checksum rule, and raises `ValueError` on invalid ports.
  - `parse_eth_ipv4_udp(frame)` decodes Ethernet II, IPv4 (including IPv4
    options), and UDP frames, and returns a dict with `src_ip`, `dst_ip`,
    `src_port`, `dst_port`, and `payload` trimmed to the UDP length. Reject
    truncated or non-IPv4/non-UDP frames with `ValueError`.
  - `run_punch(bind_host, peer_ip, peer_ports, token, timeout=2.5, max_sockets=64)`
    uses UDP sockets bound to `bind_host` to exchange `b"PUNCH:" + token` and
    `b"PUNCH-ACK:" + token` across both Cone-to-Cone and Symmetric-to-Cone
    loopback relays, ignores mismatched tokens, closes sockets before
    returning, and returns `(peer_ip, peer_port)` or `None` on timeout or
    non-positive/non-finite limits.
- In `/app/ops-sync`:
  - Read a WireGuard INI config from stdin and write it to `OPS_SYNC_WG_CONF`
    (default `/etc/wireguard/wg0.conf`) with mode `0600` regardless of `umask`,
    refusing symlinks.
  - Reload interface `wg0` in place using `wg syncconf` (resolved on `PATH`)
    without dropping the interface via `wg-quick down` or `wg-quick up`.
  - Allow only safe WireGuard config keys. Reject `Table`, unknown keys,
    unsafe hook or persistence keys, control or shell metacharacters, malformed
    sections, and traversal paths with a non-zero exit before touching the
    config file or invoking `wg`.
  - Reject non-global endpoints with a non-zero exit before touching the config
    file or invoking `wg`, including private, loopback, link-local, multicast,
    CGNAT, NAT64, unspecified, reserved, IPv4-mapped or IPv4-translated IPv6
    addresses (including public ones), IPv6 zone IDs, and hostnames.
- `/etc/ufw/user.rules.mock` allows inbound WAN `51820/udp` traffic while
  keeping unrelated rules intact (default deny incoming, SSH restricted to
  `192.168.50.0/24`).
