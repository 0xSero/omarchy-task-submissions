"""Separate, offline verifier for VPN DNS preservation (PR #14350)."""

import importlib.machinery
import importlib.util
import json
import os
import shutil
import subprocess
from pathlib import Path

DNS_BIN = "/app/omarchy/bin/omarchy-dns"
DISPATCH_BIN = "/app/omarchy/bin/omarchy-dns-dispatch"
CAPTIVE_BIN = "/app/omarchy/bin/omarchy-network-captive-dns"

NM_GLOBAL_CONF = Path("/etc/NetworkManager/conf.d/20-omarchy-dns.conf")
NM_DISPATCH_LINK = Path("/etc/NetworkManager/dispatcher.d/90-omarchy-dns")
RESOLVED_CONF = Path("/etc/systemd/resolved.conf")
STATE_FILE = Path("/var/lib/omarchy-dns-test/state.json")
CALLS_LOG = Path("/var/lib/omarchy-dns-test/calls.log")


def base_connections() -> dict:
    return {
        "connections": {
            "wifi-1": {
                "connection.type": "802-11-wireless",
                "connection.controller": "",
                "ipv4.method": "auto",
                "ipv4.ignore-auto-dns": "no",
                "ipv4.dns": "",
                "ipv6.method": "auto",
                "ipv6.ignore-auto-dns": "no",
                "ipv6.dns": "",
                "GENERAL.DBUS-PATH": "/org/freedesktop/NetworkManager/ActiveConnection/1",
            },
            "eth-no-v6": {
                "connection.type": "802-3-ethernet",
                "connection.controller": "",
                "ipv4.method": "auto",
                "ipv4.ignore-auto-dns": "no",
                "ipv4.dns": "",
                "ipv6.method": "disabled",
                "ipv6.ignore-auto-dns": "no",
                "ipv6.dns": "",
                "GENERAL.DBUS-PATH": "/org/freedesktop/NetworkManager/ActiveConnection/2",
            },
            "vpn-1": {
                "connection.type": "vpn",
                "connection.controller": "",
                "ipv4.method": "auto",
                "ipv4.ignore-auto-dns": "no",
                "ipv4.dns": "10.99.0.53",
                "ipv6.method": "auto",
                "ipv6.ignore-auto-dns": "no",
                "ipv6.dns": "",
                "GENERAL.DBUS-PATH": "/org/freedesktop/NetworkManager/ActiveConnection/3",
            },
            "wg-1": {
                "connection.type": "wireguard",
                "connection.controller": "",
                "ipv4.method": "manual",
                "ipv4.ignore-auto-dns": "no",
                "ipv4.dns": "10.88.0.53",
                "ipv6.method": "disabled",
                "ipv6.ignore-auto-dns": "no",
                "ipv6.dns": "",
                "GENERAL.DBUS-PATH": "/org/freedesktop/NetworkManager/ActiveConnection/4",
            },
            "br-port-1": {
                "connection.type": "802-3-ethernet",
                "connection.controller": "br0",
                "ipv4.method": "",
                "ipv4.ignore-auto-dns": "",
                "ipv4.dns": "",
                "ipv6.method": "",
                "ipv6.ignore-auto-dns": "",
                "ipv6.dns": "",
                "GENERAL.DBUS-PATH": "",
            },
            "hotspot-1": {
                "connection.type": "802-11-wireless",
                "connection.controller": "",
                "ipv4.method": "shared",
                "ipv4.ignore-auto-dns": "no",
                "ipv4.dns": "",
                "ipv6.method": "ignore",
                "ipv6.ignore-auto-dns": "no",
                "ipv6.dns": "",
                "GENERAL.DBUS-PATH": "",
            },
            "ext-1": {
                "connection.type": "802-3-ethernet",
                "connection.controller": "",
                "ipv4.method": "auto",
                "ipv4.ignore-auto-dns": "no",
                "ipv4.dns": "",
                "ipv6.method": "auto",
                "ipv6.ignore-auto-dns": "no",
                "ipv6.dns": "",
                "GENERAL.DBUS-PATH": "/org/freedesktop/NetworkManager/ActiveConnection/99",
            },
        },
        "devices": [
            {"device": "wlan0", "type": "wifi", "state": "connected"},
            {"device": "eth0", "type": "ethernet", "state": "connected"},
            {"device": "tun0", "type": "tun", "state": "connected"},
        ],
        "dbus_flags": {
            "/org/freedesktop/NetworkManager/ActiveConnection/1": 0,
            "/org/freedesktop/NetworkManager/ActiveConnection/2": 0,
            "/org/freedesktop/NetworkManager/ActiveConnection/3": 0,
            "/org/freedesktop/NetworkManager/ActiveConnection/4": 0,
            "/org/freedesktop/NetworkManager/ActiveConnection/99": 0x80,  # external
        },
        "fail_modify": [],
    }


def reset(state: dict | None = None) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state if state is not None else base_connections(), indent=2))
    CALLS_LOG.write_text("")
    NM_GLOBAL_CONF.parent.mkdir(parents=True, exist_ok=True)
    NM_GLOBAL_CONF.write_text("[global-dns-domain-*]\nservers=1.1.1.1\n")
    if NM_DISPATCH_LINK.exists() or NM_DISPATCH_LINK.is_symlink():
        NM_DISPATCH_LINK.unlink()
    RESOLVED_CONF.write_text("[Resolve]\nDNSOverTLS=no\n")


def read_state() -> dict:
    return json.loads(STATE_FILE.read_text())


def calls() -> list[str]:
    return [l for l in CALLS_LOG.read_text().splitlines() if l.strip()]


def run_cmd(cmd: list[str], stdin_text: str | None = None, extra_env: dict | None = None) -> subprocess.CompletedProcess:
    env = {
        "HOME": "/home/demo",
        "OMARCHY_PATH": "/app/omarchy",
        "PATH": "/app/omarchy/bin:/usr/local/bin:/usr/bin:/bin",
        "DNS_TEST_STATE": str(STATE_FILE),
        "DNS_TEST_LOG": str(CALLS_LOG),
        "LANG": "C.UTF-8",
    }
    if extra_env:
        env.update(extra_env)
    return subprocess.run(cmd, env=env, input=stdin_text, capture_output=True, text=True, timeout=15.0)


def load_captive_module():
    loader = importlib.machinery.SourceFileLoader("omarchy_captive_dns", CAPTIVE_BIN)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


def test_cloudflare_pins_uplinks_and_preserves_vpns() -> None:
    reset()
    res = run_cmd([DNS_BIN, "Cloudflare"])
    assert res.returncode == 0, f"Cloudflare rc={res.returncode} stderr={res.stderr}"

    # Must remove legacy [global-dns] file that broke VPNs
    assert not NM_GLOBAL_CONF.exists(), "20-omarchy-dns.conf ([global-dns]) was not removed!"
    # Must install dispatcher symlink
    assert NM_DISPATCH_LINK.is_symlink() and os.readlink(NM_DISPATCH_LINK) == "/usr/bin/omarchy-dns-dispatch", (
        "90-omarchy-dns dispatcher symlink missing or wrong target"
    )

    conns = read_state()["connections"]
    # wifi-1 gets both IPv4 & IPv6 Cloudflare
    assert conns["wifi-1"]["ipv4.ignore-auto-dns"] == "yes"
    assert conns["wifi-1"]["ipv4.dns"] == "1.1.1.1,1.0.0.1"
    assert conns["wifi-1"]["ipv6.ignore-auto-dns"] == "yes"
    assert conns["wifi-1"]["ipv6.dns"] == "2606:4700:4700::1111,2606:4700:4700::1001"

    # eth-no-v6 gets IPv4 only, IPv6 untouched
    assert conns["eth-no-v6"]["ipv4.ignore-auto-dns"] == "yes"
    assert conns["eth-no-v6"]["ipv4.dns"] == "1.1.1.1,1.0.0.1"
    assert conns["eth-no-v6"]["ipv6.dns"] == ""

    # VPNs, bridge port, hotspot, and external connection are UNTOUCHED
    assert conns["vpn-1"]["ipv4.dns"] == "10.99.0.53" and conns["vpn-1"]["ipv4.ignore-auto-dns"] == "no"
    assert conns["wg-1"]["ipv4.dns"] == "10.88.0.53" and conns["wg-1"]["ipv4.ignore-auto-dns"] == "no"
    assert conns["br-port-1"]["ipv4.dns"] == ""
    assert conns["hotspot-1"]["ipv4.dns"] == "" and conns["hotspot-1"]["ipv4.ignore-auto-dns"] == "no"
    assert conns["ext-1"]["ipv4.dns"] == "" and conns["ext-1"]["ipv4.ignore-auto-dns"] == "no"

    # Provider query reads resolved.conf
    q = run_cmd([DNS_BIN])
    assert q.returncode == 0 and q.stdout.strip() == "Cloudflare", f"unexpected provider: {q.stdout!r}"

    # Reapply runs on wifi/ethernet, NOT on tun0
    log_lines = calls()
    assert "nmcli reapply wlan0" in log_lines and "nmcli reapply eth0" in log_lines
    assert "nmcli reapply tun0" not in log_lines
    print("PASS cloudflare-pins-uplinks-preserves-vpns")


def test_dispatcher_pins_new_uplink_skips_pinned_and_vpns() -> None:
    reset()
    assert run_cmd([DNS_BIN, "Cloudflare"]).returncode == 0

    # Add a brand new Wi-Fi profile created after Cloudflare was chosen
    st = read_state()
    st["connections"]["wifi-new"] = {
        "connection.type": "802-11-wireless",
        "connection.controller": "",
        "ipv4.method": "auto",
        "ipv4.ignore-auto-dns": "no",
        "ipv4.dns": "",
        "ipv6.method": "auto",
        "ipv6.ignore-auto-dns": "no",
        "ipv6.dns": "",
        "GENERAL.DBUS-PATH": "",
    }
    STATE_FILE.write_text(json.dumps(st, indent=2))
    CALLS_LOG.write_text("")

    # 1. 'down' action is ignored
    r_down = run_cmd([DISPATCH_BIN, "wlan1", "down"], extra_env={"CONNECTION_UUID": "wifi-new", "DEVICE_IFACE": "wlan1"})
    assert r_down.returncode == 0
    assert read_state()["connections"]["wifi-new"]["ipv4.dns"] == ""

    # 2. 'up' on wifi-new pins it and reapplies wlan1
    r_up = run_cmd([DISPATCH_BIN, "wlan1", "up"], extra_env={"CONNECTION_UUID": "wifi-new", "DEVICE_IFACE": "wlan1"})
    assert r_up.returncode == 0, f"dispatch up stderr={r_up.stderr}"
    c_new = read_state()["connections"]["wifi-new"]
    assert c_new["ipv4.dns"] == "1.1.1.1,1.0.0.1" and c_new["ipv4.ignore-auto-dns"] == "yes"
    assert "nmcli reapply wlan1" in calls()

    # 3. Second 'up' on already-pinned wifi-new skips redundant modify/reapply
    CALLS_LOG.write_text("")
    r_dup = run_cmd([DISPATCH_BIN, "wlan1", "up"], extra_env={"CONNECTION_UUID": "wifi-new", "DEVICE_IFACE": "wlan1"})
    assert r_dup.returncode == 0
    assert not any(l.startswith("nmcli modify ") for l in calls()), f"redundant modify on pinned profile: {calls()}"

    # 4. 'up' on vpn-1 does NOT modify VPN DNS
    CALLS_LOG.write_text("")
    r_vpn = run_cmd([DISPATCH_BIN, "tun0", "up"], extra_env={"CONNECTION_UUID": "vpn-1", "DEVICE_IFACE": "tun0"})
    assert r_vpn.returncode == 0
    assert read_state()["connections"]["vpn-1"]["ipv4.dns"] == "10.99.0.53"
    assert not any(l.startswith("nmcli modify ") for l in calls())
    print("PASS dispatcher-pins-new-skips-pinned-and-vpns")


def test_dhcp_resets_uplinks_leaves_vpns() -> None:
    reset()
    assert run_cmd([DNS_BIN, "Google"]).returncode == 0
    assert read_state()["connections"]["wifi-1"]["ipv4.dns"] == "8.8.8.8,8.8.4.4"

    res = run_cmd([DNS_BIN, "DHCP"])
    assert res.returncode == 0, f"DHCP rc={res.returncode} stderr={res.stderr}"
    assert not NM_GLOBAL_CONF.exists()
    conns = read_state()["connections"]
    assert conns["wifi-1"]["ipv4.dns"] == "" and conns["wifi-1"]["ipv4.ignore-auto-dns"] == "no"
    assert conns["wifi-1"]["ipv6.dns"] == "" and conns["wifi-1"]["ipv6.ignore-auto-dns"] == "no"
    assert conns["eth-no-v6"]["ipv4.dns"] == "" and conns["eth-no-v6"]["ipv4.ignore-auto-dns"] == "no"
    assert conns["vpn-1"]["ipv4.dns"] == "10.99.0.53"
    assert conns["wg-1"]["ipv4.dns"] == "10.88.0.53"
    q = run_cmd([DNS_BIN])
    assert q.stdout.strip() == "DHCP", f"expected DHCP, got {q.stdout!r}"
    print("PASS dhcp-resets-uplinks-leaves-vpns")


def test_partial_modify_failure_continues_and_exits_1() -> None:
    st = base_connections()
    st["fail_modify"] = ["wifi-1"]
    reset(st)

    res = run_cmd([DNS_BIN, "Cloudflare"])
    assert res.returncode == 1, f"expected rc=1 when one profile failed modify, got {res.returncode}"
    # Remaining profile eth-no-v6 AND resolved.conf STILL got updated
    assert read_state()["connections"]["eth-no-v6"]["ipv4.dns"] == "1.1.1.1,1.0.0.1"
    assert "1.1.1.1#cloudflare-dns.com" in RESOLVED_CONF.read_text()
    print("PASS partial-modify-failure-continues")


def test_captive_dns_reads_resolved_conf() -> None:
    reset()
    assert run_cmd([DNS_BIN, "Cloudflare"]).returncode == 0
    assert not NM_GLOBAL_CONF.exists()

    mod = load_captive_module()
    pinned = mod.read_pinned_servers(RESOLVED_CONF)
    assert pinned == ["1.1.1.1", "1.0.0.1", "2606:4700:4700::1111", "2606:4700:4700::1001"], (
        f"captive-dns read_pinned_servers mismatch: {pinned!r}"
    )

    assert run_cmd([DNS_BIN, "DHCP"]).returncode == 0
    assert mod.read_pinned_servers(RESOLVED_CONF) == [], "captive-dns must return [] under DHCP"
    print("PASS captive-dns-reads-resolved-conf")


def main() -> None:
    for p in (DNS_BIN, DISPATCH_BIN, CAPTIVE_BIN):
        assert Path(p).is_file(), f"Missing {p}"

    test_cloudflare_pins_uplinks_and_preserves_vpns()
    test_dispatcher_pins_new_uplink_skips_pinned_and_vpns()
    test_dhcp_resets_uplinks_leaves_vpns()
    test_partial_modify_failure_continues_and_exits_1()
    test_captive_dns_reads_resolved_conf()
    print("all checks passed")


if __name__ == "__main__":
    main()
