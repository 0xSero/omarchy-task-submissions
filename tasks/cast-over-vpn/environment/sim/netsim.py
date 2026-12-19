"""Simulated kernel network state for this offline container.

The container has no real LAN, Wi-Fi or VPN. The laptop's interfaces and
routing table live in a JSON file (default /etc/netsim/state.json, override
with $NETSIM_STATE) shaped like `ip -j addr` / `ip -j route` output:

    {"links": [...ip -j addr objects...], "routes": [...ip -j route objects...]}

The `ip` command in this container reads the same file. Route selection
follows the kernel: longest matching prefix first, then lowest metric.
"""

import errno
import ipaddress
import json
import os

DEFAULT_STATE = "/etc/netsim/state.json"


def state_path():
    return os.environ.get("NETSIM_STATE") or DEFAULT_STATE


def load_state(path=None):
    with open(path or state_path()) as f:
        state = json.load(f)
    state.setdefault("links", [])
    state.setdefault("routes", [])
    return state


def links(state=None):
    return (state or load_state())["links"]


def routes(state=None):
    return (state or load_state())["routes"]


def _is_up(link):
    return "UP" in link.get("flags", []) or link.get("operstate") == "UP"


def addresses(state=None, family="inet"):
    """Yield (ifname, ipaddress.IPv4Interface) for every address."""
    state = state or load_state()
    for link in state["links"]:
        for a in link.get("addr_info", []):
            if a.get("family") == family:
                yield link["ifname"], ipaddress.ip_interface(f"{a['local']}/{a['prefixlen']}")


def _route_net(route):
    dst = route.get("dst", "default")
    if dst == "default":
        return ipaddress.ip_network("0.0.0.0/0")
    return ipaddress.ip_network(dst, strict=False)


def route_get(dst, state=None):
    """Equivalent of `ip -j route get DST` (first object)."""
    state = state or load_state()
    target = ipaddress.ip_address(dst)
    up = {l["ifname"] for l in state["links"] if _is_up(l)}
    best = None
    for r in state["routes"]:
        if r.get("type", "unicast") != "unicast" or r.get("dev") not in up:
            continue
        net = _route_net(r)
        if target.version != net.version or target not in net:
            continue
        key = (-net.prefixlen, r.get("metric", 0))
        if best is None or key < best[0]:
            best = (key, r)
    if best is None:
        raise OSError(errno.ENETUNREACH, "Network is unreachable")
    r = best[1]
    src = r.get("prefsrc")
    if not src:
        for ifname, iface in addresses(state):
            if ifname == r["dev"]:
                src = str(iface.ip)
                break
    if not src:
        raise OSError(errno.EADDRNOTAVAIL, "Cannot assign requested address")
    out = {"dst": str(target), "dev": r["dev"], "prefsrc": src, "flags": [], "uid": 0, "cache": []}
    if r.get("gateway"):
        out = {"dst": str(target), "gateway": r["gateway"], **{k: v for k, v in out.items() if k != "dst"}}
    return out


def udp_source_address(dst, state=None):
    """What getsockname() returns after socket(AF_INET, SOCK_DGRAM).connect((dst, port)).

    The kernel picks the source address of the route it would use to reach
    `dst`; no packet is sent.
    """
    return route_get(dst, state)["prefsrc"]
