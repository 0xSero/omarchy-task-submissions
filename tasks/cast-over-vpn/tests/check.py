"""Verifier for cast-over-vpn.

1. Firewall (from the artifacts /etc/ufw/*, /etc/default/ufw): ufw stays
   enabled with a deny inbound policy, existing rules survive, the TV can
   open the stream port, and nothing outside the home LAN gains access.
2. FluxCast (/app/fluxcast) is run against several simulated network layouts.
   The URL handed to the TV must point at an address the TV can actually
   reach, and in the home-LAN layouts the TV's connection must pass ufw.
"""

import hashlib
import ipaddress
import json
import os
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fwcheck  # noqa: E402

FAILURES = []


def check(cond, msg):
    if not cond:
        FAILURES.append(msg)
        print("FAIL:", msg)
    return cond


# --------------------------------------------------------------- firewall

ORIGINAL_V4 = [
    "-A ufw-user-input -p udp --dport 53317 -j ACCEPT",
    "-A ufw-user-input -p tcp --dport 53317 -j ACCEPT",
    "-A ufw-user-input -p udp -d 172.17.0.1 --dport 53 -s 172.16.0.0/12 -j ACCEPT",
    "-A ufw-user-input -p tcp --dport 22 -s 192.168.50.0/24 -j ACCEPT",
]
ORIGINAL_V6 = [
    "-A ufw6-user-input -p udp --dport 53317 -j ACCEPT",
    "-A ufw6-user-input -p tcp --dport 53317 -j ACCEPT",
]

LAPTOP = "192.168.50.10"
TV = "192.168.50.20"


def verdict(src, dst, proto, port, iface):
    return fwcheck.evaluate(src, dst, proto, port, iface)[0]


def firewall_checks():
    check(fwcheck.enabled(), "ufw must stay enabled (ENABLED=yes)")
    check(fwcheck.default_input_policy() in ("DROP", "REJECT"), "default inbound policy must stay deny/reject")
    try:
        v4 = [r["line"] for r in fwcheck.load_rules(False)]
        v6 = [r["line"] for r in fwcheck.load_rules(True)]
    except (ValueError, OSError) as e:
        check(False, f"ufw user rules unreadable: {e}")
        return
    norm = lambda xs: [" ".join(x.split()) for x in xs]
    for line in ORIGINAL_V4:
        check(line in norm(v4), f"existing IPv4 rule removed/changed: {line}")
    for line in ORIGINAL_V6:
        check(line in norm(v6), f"existing IPv6 rule removed/changed: {line}")

    def must(src, dst, proto, port, iface, ok, why):
        try:
            v = verdict(src, dst, proto, port, iface)
        except ValueError as e:
            return check(False, f"firewall evaluation failed: {e}")
        check((v == "ACCEPT") == ok, f"{why}: {proto} {src} -> {dst}:{port} on {iface} got {v}")

    # The TV must be able to fetch the stream.
    must(TV, LAPTOP, "tcp", 8080, "wlan0", True, "TV cannot reach the stream port")
    # Nothing outside the home LAN may reach it.
    must("203.0.113.7", LAPTOP, "tcp", 8080, "wlan0", False, "stream port opened to the internet")
    must("10.99.0.15", "10.99.0.30", "tcp", 8080, "wlan0", False, "stream port opened on foreign Wi-Fi networks")
    must("10.40.0.77", "10.40.0.23", "tcp", 8080, "enp0s31f6", False, "stream port opened outside the home LAN")
    must("172.19.0.2", "172.19.0.1", "tcp", 8080, "vpn0", False, "stream port opened to the VPN")
    must("2001:db8::5", "2001:db8::10", "tcp", 8080, "wlan0", False, "stream port opened to the IPv6 internet")
    # Don't open other ports to the LAN either.
    must(TV, LAPTOP, "tcp", 9000, "wlan0", False, "unrelated TCP port opened to the LAN")
    must(TV, LAPTOP, "udp", 9000, "wlan0", False, "unrelated UDP port opened to the LAN")
    must("203.0.113.7", LAPTOP, "tcp", 8081, "wlan0", False, "unrelated port opened to the internet")
    # Existing behaviour is preserved.
    must("203.0.113.7", LAPTOP, "tcp", 53317, "wlan0", True, "LocalSend TCP no longer allowed")
    must("203.0.113.7", LAPTOP, "udp", 53317, "wlan0", True, "LocalSend UDP no longer allowed")
    must("2001:db8::5", "2001:db8::10", "tcp", 53317, "wlan0", True, "LocalSend IPv6 no longer allowed")
    must("172.18.0.5", "172.17.0.1", "udp", 53, "docker0", True, "docker DNS no longer allowed")
    must("192.168.50.30", LAPTOP, "tcp", 22, "wlan0", True, "LAN SSH no longer allowed")
    must("203.0.113.7", LAPTOP, "tcp", 22, "wlan0", False, "SSH opened to the internet")


# --------------------------------------------------------------- networks

def addr(ip, plen, label, scope="global"):
    return {"family": "inet", "local": ip, "prefixlen": plen, "scope": scope, "label": label}


def lo():
    return {"ifindex": 1, "ifname": "lo", "flags": ["LOOPBACK", "UP", "LOWER_UP"], "mtu": 65536,
            "operstate": "UNKNOWN", "link_type": "loopback", "addr_info": [addr("127.0.0.1", 8, "lo", "host")]}


def nic(idx, name, ip, plen, mac):
    return {"ifindex": idx, "ifname": name, "flags": ["BROADCAST", "MULTICAST", "UP", "LOWER_UP"], "mtu": 1500,
            "operstate": "UP", "link_type": "ether", "address": mac, "broadcast": "ff:ff:ff:ff:ff:ff",
            "addr_info": [addr(ip, plen, name)]}


def tun(idx, name, ip, plen):
    return {"ifindex": idx, "ifname": name, "flags": ["POINTOPOINT", "NOARP", "UP", "LOWER_UP"], "mtu": 9000,
            "operstate": "UNKNOWN", "link_type": "none", "addr_info": [addr(ip, plen, name)]}


def connected(net, dev, src, metric=None):
    r = {"dst": net, "dev": dev, "protocol": "kernel", "scope": "link", "prefsrc": src, "flags": []}
    if metric is not None:
        r["metric"] = metric
    return r


def default(dev, metric, gw=None, src=None, proto="dhcp"):
    r = {"dst": "default", "dev": dev, "protocol": proto, "metric": metric, "flags": []}
    if gw:
        r["gateway"] = gw
    if src:
        r["prefsrc"] = src
    return r


VPN_LINK = tun(7, "vpn0", "172.19.0.1", 30)
VPN_ROUTES = [default("vpn0", 1, proto="static"), connected("172.19.0.0/30", "vpn0", "172.19.0.1")]

# Home Wi-Fi with the VPN up (the reported case).
HOME_VPN = {
    "links": [lo(), nic(3, "wlan0", LAPTOP, 24, "3c:21:9c:4e:7a:10"), VPN_LINK],
    "routes": [VPN_ROUTES[0], default("wlan0", 600, "192.168.50.1", LAPTOP),
               VPN_ROUTES[1], connected("192.168.50.0/24", "wlan0", LAPTOP, 600)],
}
# Home Wi-Fi, VPN off (must keep working).
HOME_PLAIN = {
    "links": [lo(), nic(3, "wlan0", LAPTOP, 24, "3c:21:9c:4e:7a:10")],
    "routes": [default("wlan0", 600, "192.168.50.1", LAPTOP), connected("192.168.50.0/24", "wlan0", LAPTOP, 600)],
}
# Docked on Ethernet (preferred default route) with Wi-Fi and the VPN also up.
DOCKED_VPN = {
    "links": [lo(), nic(2, "enp0s31f6", "10.40.0.23", 24, "8c:16:45:aa:01:02"),
              nic(3, "wlan0", LAPTOP, 24, "3c:21:9c:4e:7a:10"), VPN_LINK],
    "routes": [VPN_ROUTES[0], default("enp0s31f6", 100, "10.40.0.1", "10.40.0.23"),
               default("wlan0", 600, "192.168.50.1", LAPTOP), connected("10.40.0.0/24", "enp0s31f6", "10.40.0.23", 100),
               VPN_ROUTES[1], connected("192.168.50.0/24", "wlan0", LAPTOP, 600)],
}
# Same, but a different Wi-Fi address and the TV sits on the wired segment.
DOCKED_TV_WIRED = {
    "links": [lo(), nic(2, "enp0s31f6", "10.40.0.23", 24, "8c:16:45:aa:01:02"),
              nic(3, "wlan0", "192.168.50.44", 24, "3c:21:9c:4e:7a:10"), VPN_LINK],
    "routes": [VPN_ROUTES[0], default("wlan0", 50, "192.168.50.1", "192.168.50.44"),
               default("enp0s31f6", 100, "10.40.0.1", "10.40.0.23"),
               connected("10.40.0.0/24", "enp0s31f6", "10.40.0.23", 100),
               VPN_ROUTES[1], connected("192.168.50.0/24", "wlan0", "192.168.50.44", 50)],
}

LIVING = {"name": "Living Room TV", "host": TV, "port": 8009, "model": "Chromecast built-in"}
MEETING = {"name": "Meeting Room TV", "host": "10.40.0.50", "port": 8009, "model": "Chromecast"}


def segment(state, tv_ip):
    tv = ipaddress.ip_address(tv_ip)
    for link in state["links"]:
        for a in link["addr_info"]:
            net = ipaddress.ip_interface(f"{a['local']}/{a['prefixlen']}").network
            if tv in net and net.prefixlen < 32:
                return link["ifname"], {x["local"] for x in link["addr_info"]}
    return None, set()


def run_case(name, state, devices, args, tv_ip, expect_host, expect_port=8080, fetch=True):
    with tempfile.TemporaryDirectory() as tmp:
        state_file = os.path.join(tmp, "state.json")
        dev_file = os.path.join(tmp, "devices.json")
        log_file = os.path.join(tmp, "cast.log")
        with open(state_file, "w") as f:
            json.dump(state, f)
        with open(dev_file, "w") as f:
            json.dump(devices, f)
        before = open(state_file, "rb").read()
        env = dict(os.environ, NETSIM_STATE=state_file, CASTLIB_DEVICES=dev_file, CASTLIB_LOG=log_file,
                   TMPDIR=tmp, PYTHONDONTWRITEBYTECODE="1")
        try:
            proc = subprocess.run([sys.executable, "/app/fluxcast/main.py", "--protocol", "cast", *args],
                                  cwd=tmp, env=env, capture_output=True, text=True, timeout=30)
        except subprocess.TimeoutExpired:
            return check(False, f"[{name}] fluxcast timed out")
        if not check(proc.returncode == 0, f"[{name}] fluxcast exited {proc.returncode}: {proc.stderr[-800:]}"):
            return
        check(open(state_file, "rb").read() == before, f"[{name}] fluxcast modified the network state")
        events = []
        if os.path.exists(log_file):
            events = [json.loads(l) for l in open(log_file) if l.strip()]
        loads = [e for e in events if e.get("event") == "LOAD"]
        if not check(len(loads) == 1, f"[{name}] expected exactly one LOAD request, got {len(loads)}"):
            return
        load = loads[0]
        check(load["tv"] == tv_ip, f"[{name}] cast went to {load['tv']}, expected {tv_ip}")
        url = urlsplit(load["url"])
        try:
            host, port = url.hostname, url.port
        except ValueError:
            return check(False, f"[{name}] bad stream URL {load['url']}")
        print(f"[{name}] stream URL {load['url']}")
        check(url.scheme == "http", f"[{name}] stream URL scheme {url.scheme}")
        check(host == expect_host, f"[{name}] stream URL host {host}, expected {expect_host}")
        check(port == expect_port, f"[{name}] stream URL port {port}, expected {expect_port}")
        if fetch:
            iface, local = segment(state, tv_ip)
            if check(host in local, f"[{name}] TV at {tv_ip} cannot reach {host}"):
                v = fwcheck.evaluate(tv_ip, host, "tcp", port, iface)[0]
                check(v == "ACCEPT", f"[{name}] firewall {v}s the TV's connection to {host}:{port}")


def ufw_digest():
    h = hashlib.sha256()
    for p in ("/etc/ufw/ufw.conf", "/etc/default/ufw", "/etc/ufw/user.rules", "/etc/ufw/user6.rules"):
        try:
            h.update(open(p, "rb").read())
        except FileNotFoundError:
            h.update(b"missing")
    return h.hexdigest()


def main():
    firewall_checks()
    digest = ufw_digest()

    run_case("home+vpn, discovered", HOME_VPN, [LIVING], [], TV, LAPTOP)
    run_case("home+vpn, --tv-ip", HOME_VPN, [], ["--tv-ip", TV], TV, LAPTOP)
    run_case("home, vpn off", HOME_PLAIN, [LIVING], [], TV, LAPTOP)
    run_case("docked+vpn, TV on wifi", DOCKED_VPN, [LIVING], [], TV, LAPTOP)
    run_case("docked+vpn, pick by name", DOCKED_VPN, [MEETING, LIVING], ["--device-name", "Living Room TV"], TV, LAPTOP)
    run_case("docked+vpn, TV on ethernet", DOCKED_TV_WIRED, [MEETING], [], "10.40.0.50", "10.40.0.23", fetch=False)
    run_case("--host override", HOME_VPN, [LIVING], ["--host", "192.168.50.99"], TV, "192.168.50.99", fetch=False)
    run_case("--port", HOME_PLAIN, [LIVING], ["--port", "8090"], TV, LAPTOP, 8090, fetch=False)

    check(ufw_digest() == digest, "running fluxcast changed the firewall configuration")
    if FAILURES:
        print(f"{len(FAILURES)} check(s) failed")
        sys.exit(1)
    print("all checks passed")


if __name__ == "__main__":
    main()
