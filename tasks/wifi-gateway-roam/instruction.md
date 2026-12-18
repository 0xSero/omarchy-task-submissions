# Sharing follows me to the wrong Wi-Fi

My Omarchy PC shares one Wi-Fi interface with selected devices. Since enabling
a VPN, the sharing panel sometimes selects a tunnel. On returning home from
another access point I found stale firewall entries. Turning sharing off
also broke another app's forwarding.

Repair /app/gateway.py and /app/uplink.py. Run python gateway.py < roam.json.
Input is a JSON array of NetworkManager dispatcher snapshots, output one JSON
array of desired states, one per event. The first item is the initial state.
Every following item is a full observation. Keep everything offline. This
planner never applies system changes.

* Each observation supplies enabled, connections, routes and clients. Connections
  have dev, kind, up and an IPv4 address/prefix in addr. Routes have dst, dev,
  via and numeric metric. Each device appears at most once in connections.
  Consider only default routes (default or 0.0.0.0/0) on up wifi connections
  whose router is a different usable host on that subnet. Choose the lowest
  metric, then lexicographically smallest dev. Ignore VPN and wired routes.
* Clients are opt-in IPv4 strings. Keep distinct usable addresses on the chosen
  subnet except the PC and router. Ignore malformed strings and IPv6. Neither
  subnet endpoint is usable, even on /31 or /32. Interface addresses and
  routers are well-formed IPv4. Do not fall back to a worse link for a client.
* Rebuild only rules with owner "lens". Preserve every foreign rule, including
  unrecognised fields, in original order. Append one rule per valid client
  in numeric IP order, shaped as in the starting code. Use the same ingress
  and egress device. An active rule represents forwarding plus masquerade.
* If enabled with at least one valid client, set forwarding true. Save the
  previous boolean once in saved (null means no active ownership). Repeated
  events and direct roams must keep that original value. If disabled, offline
  or without eligible clients, remove owned rules, restore saved if present
  and clear it. Preserve unrelated top-level state. Each output must be an
  independent snapshot. The initial state can be a previous active result.
