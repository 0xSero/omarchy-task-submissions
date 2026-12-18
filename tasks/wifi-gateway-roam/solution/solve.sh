#!/bin/bash
set -eu
cat > /app/uplink.py <<'END_FILE'
from ipaddress import IPv4Address, IPv4Interface


def select(event):
    links = {c["dev"]: IPv4Interface(c["addr"]) for c in event["connections"]
             if c["up"] and c["kind"] == "wifi"}
    for route in sorted(event["routes"], key=lambda r: (r["metric"], r["dev"])):
        dev = route["dev"]
        if route["dst"] not in ("default", "0.0.0.0/0") or dev not in links:
            continue
        link = links[dev]
        net = link.network
        router = IPv4Address(route["via"])
        excluded = {net.network_address, net.broadcast_address, link.ip}
        if router not in net or router in excluded:
            continue
        excluded.add(router)
        local = set()
        for raw in event["clients"]:
            try:
                ip = IPv4Address(raw)
            except ValueError:
                continue
            if ip in net and ip not in excluded:
                local.add(ip)
        return dev, [str(ip) for ip in sorted(local)]
    return None, []
END_FILE
cat > /app/gateway.py <<'END_FILE'
import json
import sys
from uplink import select


def reconcile(state, event):
    dev, clients = select(event)
    rules = [r for r in state["rules"] if r.get("owner") != "lens"]
    saved = state["saved"]
    forwarding = state["forwarding"]
    if event["enabled"] and clients:
        if saved is None:
            saved = forwarding
        forwarding = True
        rules.extend(dict(owner="lens", source=address, ingress=dev,
                          egress=dev, masquerade=True) for address in clients)
    elif saved is not None:
        forwarding, saved = saved, None
    return dict(state, rules=rules, saved=saved, forwarding=forwarding)


if __name__ == "__main__":
    state, *events = json.load(sys.stdin)
    results = []
    for event in events:
        state = reconcile(state, event)
        results.append(state)
    print(json.dumps(results))
END_FILE
