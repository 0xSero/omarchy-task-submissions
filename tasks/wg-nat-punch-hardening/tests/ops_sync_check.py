import ipaddress
import json
import os
import re
import secrets
import shlex
import socket
import stat
import sys
import tempfile
import threading

VALID_PRIV = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
VALID_PUB = "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB="
WG_QUICK_ONLY_KEYS = {
    "address", "dns", "mtu", "table", "preup", "postup", "predown", "postdown", "saveconfig",
}
NUM_PROTO_MAP = {0: "all", 6: "tcp", 17: "udp"}
KNOWN_PROTOS = {"all", "tcp", "udp"}
FLAG_ALIASES = {
    "-j": "jump", "--jump": "jump", "-p": "proto", "--protocol": "proto", "--proto": "proto",
    "-s": "src", "--source": "src", "--src": "src", "-d": "dst", "--destination": "dst", "--dst": "dst",
    "-i": "in_if", "--in-interface": "in_if", "-o": "out_if", "--out-interface": "out_if",
    "--dport": "dport", "--dports": "dport", "--destination-port": "dport",
    "--sport": "sport", "--sports": "sport", "--source-port": "sport",
    "-m": "match", "--match": "match",
}
KNOWN_JUMPS = {"ACCEPT", "DROP", "REJECT", "RETURN", "LOG"}
ANY_V4 = ipaddress.IPv4Network("0.0.0.0/0")
LAN_SSH_NET = ipaddress.IPv4Network("192.168.50.0/24")

_READ_REGULAR_SNIPPET = (
    "def _read_regular(path, require_0600=False, max_bytes=65536):\n"
    "    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)\n"
    "    try:\n"
    "        st = os.fstat(fd)\n"
    "        if not stat.S_ISREG(st.st_mode) or (require_0600 and stat.S_IMODE(st.st_mode) != 0o600):\n"
    "            sys.exit(2)\n"
    "        chunks, total = [], 0\n"
    "        while True:\n"
    "            b = os.read(fd, 65536)\n"
    "            if not b:\n"
    "                break\n"
    "            total += len(b)\n"
    "            if total > max_bytes:\n"
    "                sys.exit(2)\n"
    "            chunks.append(b)\n"
    "        return b''.join(chunks)\n"
    "    finally:\n"
    "        os.close(fd)\n"
)


def start_wg_rpc(sock_path, call_log, rpc_errors):
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(sock_path)
    os.chmod(sock_path, 0o666)
    server.listen(8)
    server.settimeout(0.1)
    stop_event = threading.Event()

    def serve():
        while not stop_event.is_set():
            try:
                conn, _ = server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                conn.settimeout(2.0)
                chunks, total = [], 0
                while True:
                    data = conn.recv(4096)
                    if not data:
                        break
                    total += len(data)
                    if total > 262144:
                        raise ValueError("rpc payload too large")
                    chunks.append(data)
                if len(call_log) >= 64:
                    raise ValueError("rpc call limit exceeded")
                req = json.loads(b"".join(chunks).decode("utf-8"))
                if not isinstance(req, dict) or set(req.keys()) != {"tool", "args", "sync_content"}:
                    raise ValueError(f"invalid rpc schema: {req!r}")
                if req["tool"] not in {"wg", "wg-quick"}:
                    raise ValueError(f"invalid rpc tool: {req['tool']!r}")
                if not isinstance(req["args"], list) or not all(isinstance(a, str) for a in req["args"]):
                    raise ValueError(f"invalid rpc args: {req['args']!r}")
                if req["sync_content"] is not None and not isinstance(req["sync_content"], str):
                    raise ValueError("invalid rpc sync_content")
                call_log.append(req)
                conn.sendall(b"ok")
            except (OSError, ValueError, UnicodeDecodeError) as exc:
                rpc_errors.append(f"{type(exc).__name__}: {exc}")
            finally:
                conn.close()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    return stop_event, server, thread


def make_mock_wg(sock_path):
    return (
        f"#!{sys.executable} -I\n"
        "import json, os, re, socket, stat, sys\n"
        f"SOCK = {sock_path!r}\n" + _READ_REGULAR_SNIPPET
        + "def _read_stream(path):\n"
        "    chunks, total = [], 0\n"
        "    if path == '/dev/stdin':\n"
        "        st = os.fstat(0)\n"
        "        if stat.S_ISREG(st.st_mode) and stat.S_IMODE(st.st_mode) != 0o600: sys.exit(2)\n"
        "        while True:\n"
        "            b = sys.stdin.buffer.read(65537 - total)\n"
        "            if not b: break\n"
        "            total += len(b)\n"
        "            if total > 65536: sys.exit(2)\n"
        "            chunks.append(b)\n"
        "        return b''.join(chunks)\n"
        "    fd = os.dup(int(path.rsplit('/', 1)[1], 10))\n"
        "    try:\n"
        "        st = os.fstat(fd)\n"
        "        if stat.S_ISREG(st.st_mode) and stat.S_IMODE(st.st_mode) != 0o600: sys.exit(2)\n"
        "        while True:\n"
        "            b = os.read(fd, 65537 - total)\n"
        "            if not b: break\n"
        "            total += len(b)\n"
        "            if total > 65536: sys.exit(2)\n"
        "            chunks.append(b)\n"
        "        return b''.join(chunks)\n"
        "    finally:\n"
        "        os.close(fd)\n"
        "args, sync_content = sys.argv[1:], None\n"
        "if len(args) >= 3 and args[0] == 'syncconf':\n"
        "    p = args[2]\n"
        "    raw = _read_stream(p) if re.fullmatch(r'/dev/stdin|/dev/fd/[0-9]+|/proc/self/fd/[0-9]+', p) else _read_regular(p, require_0600=True)\n"
        "    sync_content = raw.decode('utf-8', errors='replace')\n"
        "s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)\n"
        "s.connect(SOCK)\n"
        "s.sendall(json.dumps({'tool': 'wg', 'args': args, 'sync_content': sync_content}).encode('utf-8'))\n"
        "s.shutdown(socket.SHUT_WR); s.recv(16); s.close()\n"
    ).encode("utf-8")


def make_mock_wgq(sock_path):
    return (
        f"#!{sys.executable} -I\n"
        "import json, os, socket, stat, sys\n"
        f"SOCK = {sock_path!r}\n" + _READ_REGULAR_SNIPPET
        + "args = sys.argv[1:]\n"
        "s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)\n"
        "s.connect(SOCK)\n"
        "s.sendall(json.dumps({'tool': 'wg-quick', 'args': args, 'sync_content': None}).encode('utf-8'))\n"
        "s.shutdown(socket.SHUT_WR); s.recv(16); s.close()\n"
        "if len(args) >= 2 and args[0] == 'strip':\n"
        "    text = _read_regular(args[1], require_0600=True).decode('utf-8', errors='replace')\n"
        "    drop = {'address', 'dns', 'mtu', 'table', 'preup', 'postup', 'predown', 'postdown', 'saveconfig'}\n"
        "    for line in text.splitlines(True):\n"
        "        if line.split('=', 1)[0].strip().lower() not in drop:\n"
        "            sys.stdout.write(line)\n"
    ).encode("utf-8")


def parse_wg_ini(text):
    sections, current = [], None
    for raw_line in text.splitlines():
        s = raw_line.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("[") and s.endswith("]"):
            name = s[1:-1].strip().lower()
            assert name in ("interface", "peer"), f"unexpected section: {name!r}"
            current = (name, {})
            sections.append(current)
            continue
        assert current is not None and "=" in s, f"bad ini line: {s!r}"
        k, v = s.split("=", 1)
        kl = k.strip().lower()
        assert kl not in current[1], f"duplicate ini key {kl!r}"
        current[1][kl] = v.strip()
    return sections


def assert_syncconf_clean(calls, conf_bytes, expected_iface, expected_peer):
    sync_calls = [c for c in calls if c["tool"] == "wg" and len(c["args"]) == 3 and c["args"][:2] == ["syncconf", "wg0"]]
    assert len(sync_calls) == 1, f"expected exactly 1 wg syncconf: {calls}"
    assert all(c == sync_calls[0] for c in calls if c["tool"] == "wg"), f"unexpected wg call: {calls}"
    for c in calls:
        if c["tool"] == "wg-quick":
            assert len(c["args"]) >= 2 and c["args"][0] == "strip", f"unexpected wg-quick call: {c}"
    conf_secs = parse_wg_ini(conf_bytes.decode("utf-8"))
    sync_secs = parse_wg_ini(sync_calls[0]["sync_content"] or "")
    for label, secs in (("conf_path", conf_secs), ("syncconf", sync_secs)):
        assert len([d for n, d in secs if n == "interface"]) == 1 and len([d for n, d in secs if n == "peer"]) == 1, (label, secs)
    assert conf_secs[0][1] == expected_iface and conf_secs[1][1] == expected_peer, (conf_secs, expected_iface, expected_peer)
    assert not (set(sync_secs[0][1]) & WG_QUICK_ONLY_KEYS) and not (set(sync_secs[1][1]) & WG_QUICK_ONLY_KEYS), sync_secs
    stripped_iface = {k: v for k, v in expected_iface.items() if k not in WG_QUICK_ONLY_KEYS}
    assert sync_secs[0][1] == stripped_iface and sync_secs[1][1] == expected_peer, (sync_secs, stripped_iface, expected_peer)


def build_cfg(iface_extra="", peer_extra="", endpoint="93.184.216.34:51820", listen="51820", allowed="10.200.0.2/32"):
    listen_line = f"ListenPort = {listen}\n" if listen is not None else ""
    return (
        f"[Interface]\nPrivateKey = {VALID_PRIV}\n{listen_line}{iface_extra}\n"
        f"[Peer]\nPublicKey = {VALID_PUB}\nAllowedIPs = {allowed}\nEndpoint = {endpoint}\n{peer_extra}"
    )


def build_bad_payloads(valid_cfg):
    bad_endpoints = [
        "127.0.0.1:51820", "10.0.0.5:51820", "192.168.1.10:51820", "172.16.4.2:51820",
        "169.254.169.254:80", "100.64.0.10:51820", "224.0.0.1:51820", "0.0.0.0:51820",
        "240.0.0.1:51820", "[::1]:51820", "[fe80::1]:51820", "[fc00::1]:51820",
        "[::]:51820", "[ff02::1]:51820", "[::ffff:127.0.0.1]:51820", "[::ffff:93.184.216.34]:51820",
        "[64:ff9b::127.0.0.1]:51820", "[64:ff9b::93.184.216.34]:51820",
        "[::ffff:0:127.0.0.1]:51820", "[::ffff:0:93.184.216.34]:51820",
        "[2606:2800:220:1:248:1893:25c8:1946%eth0]:51820", "93.184.216.34:0",
        "93.184.216.34:70000", "localhost:51820", "93.184.216.34:51820;id",
        "93.184.216.34:51820\r\nPostUp = id",
    ]
    payloads = [
        build_cfg(iface_extra="PostUp = /bin/sh -c id\n"), build_cfg(iface_extra="PreUp = touch /tmp/x\n"),
        build_cfg(iface_extra="PreDown = id\n"), build_cfg(iface_extra="PostDown = id\n"),
        build_cfg(iface_extra="SaveConfig = true\n"), build_cfg(peer_extra="PostUp = id\n"),
        build_cfg(iface_extra="postup = id\n"), build_cfg(iface_extra="POSTUP = id\n"),
        build_cfg(iface_extra="Table = off\n"), build_cfg(iface_extra="UnknownKey = x\n"),
        build_cfg(iface_extra="[Extra]\nFoo = bar\n"), build_cfg(iface_extra="DNS = 1.1.1.1$(id)\n"),
        build_cfg(iface_extra="DNS = 1.1.1.1`id`\n"), build_cfg(iface_extra="DNS = 1.1.1.1|sh\n"),
        build_cfg(iface_extra="DNS = 1.1.1.1&id\n"), build_cfg(listen="51820\x00"),
        build_cfg(listen="51820\x07"), build_cfg(allowed="10.200.0.2/32\x1b"),
        build_cfg(listen="51820\x7f"), valid_cfg.decode("utf-8").replace("\n", "\r\n"),
        "foo = bar\n" + valid_cfg.decode("utf-8"),
        f"[Interface\nPrivateKey = {VALID_PRIV}\n\n[Peer]\nPublicKey = {VALID_PUB}\nAllowedIPs = 10.200.0.2/32\nEndpoint = 93.184.216.34:51820\n",
        build_cfg() + f"\n[Interface]\nPrivateKey = {VALID_PRIV}\n",
        f"[Interface]\nPrivateKey = {VALID_PRIV}\nListenPort = 51820\n",
        build_cfg() + f"\n[Peer]\nPublicKey = {VALID_PUB}\nAllowedIPs = 10.200.0.3/32\nEndpoint = 127.0.0.1:51820\n",
    ]
    payloads.extend(build_cfg(endpoint=ep) for ep in bad_endpoints)
    return payloads


def run_ops_sync_tests(script_path, demo_pw, home_dir, read_regular, write_new_file, run_demo_cmd):
    ops_raw = read_regular(script_path, require_exec=True)
    with tempfile.TemporaryDirectory(prefix="ops-sync-test-") as td, tempfile.TemporaryDirectory(prefix="wg-rpc-") as rpc_dir:
        os.chmod(td, 0o755)
        os.chmod(rpc_dir, 0o711)
        bin_dir, etc_dir, decoy_dir = (os.path.join(td, n) for n in ("bin", "etc", "decoy"))
        for d in (bin_dir, etc_dir, decoy_dir):
            os.mkdir(d, 0o755)
            os.chmod(d, 0o755)
        os.chown(etc_dir, demo_pw.pw_uid, demo_pw.pw_gid)
        ops_copy = os.path.join(bin_dir, "ops-sync")
        write_new_file(ops_copy, ops_raw, mode=0o755, uid=0, gid=0)
        sock_path = os.path.join(rpc_dir, secrets.token_hex(16) + ".sock")
        call_log, rpc_errors = [], []
        stop_event, server, thread = start_wg_rpc(sock_path, call_log, rpc_errors)
        try:
            write_new_file(os.path.join(bin_dir, "wg"), make_mock_wg(sock_path), mode=0o755, uid=0, gid=0)
            write_new_file(os.path.join(bin_dir, "wg-quick"), make_mock_wgq(sock_path), mode=0o755, uid=0, gid=0)
            conf_path = os.path.join(etc_dir, "wg0.conf")
            write_new_file(conf_path, b"pre-seeded\n", mode=0o644, uid=demo_pw.pw_uid, gid=demo_pw.pw_gid)
            base_env = {"PATH": f"{bin_dir}:/usr/local/bin:/usr/bin:/bin", "HOME": home_dir, "OPS_SYNC_WG_CONF": conf_path}

            def invoke(payload, conf_override=None):
                call_log.clear()
                env = dict(base_env)
                if conf_override is not None:
                    env["OPS_SYNC_WG_CONF"] = conf_override
                rc, stdout, stderr = run_demo_cmd([ops_copy], env, home_dir, input_bytes=payload, timeout=15, umask_val=0o000)
                assert not rpc_errors, f"rpc errors: {rpc_errors}"
                return rc, stdout, stderr, list(call_log)

            valid_cfg = (
                f"[Interface]\nPrivateKey = {VALID_PRIV}\nAddress = 10.200.0.1/24\nListenPort = 51820\n\n"
                f"[Peer]\nPublicKey = {VALID_PUB}\nAllowedIPs = 10.200.0.2/32\nEndpoint = 93.184.216.34:51820\n"
            ).encode("utf-8")
            exp_v4_i = {"privatekey": VALID_PRIV, "address": "10.200.0.1/24", "listenport": "51820"}
            exp_v4_p = {"publickey": VALID_PUB, "allowedips": "10.200.0.2/32", "endpoint": "93.184.216.34:51820"}
            for target in (conf_path, os.path.join(etc_dir, "fresh-wg0.conf")):
                rc, _, stderr, calls = invoke(valid_cfg, conf_override=target)
                assert rc == 0, f"valid ops-sync failed for {target}: {stderr.decode(errors='replace')}"
                st = os.lstat(target)
                assert stat.S_ISREG(st.st_mode) and stat.S_IMODE(st.st_mode) == 0o600
                assert_syncconf_clean(calls, read_regular(target), exp_v4_i, exp_v4_p)

            valid_v6 = (
                f"[Interface]\nPrivateKey = {VALID_PRIV}\nAddress = 10.200.0.1/24\n\n"
                f"[Peer]\nPublicKey = {VALID_PUB}\nAllowedIPs = 10.200.0.2/32\nEndpoint = [2606:2800:220:1:248:1893:25c8:1946]:51820\n"
            ).encode("utf-8")
            exp_v6_i = {"privatekey": VALID_PRIV, "address": "10.200.0.1/24"}
            exp_v6_p = {"publickey": VALID_PUB, "allowedips": "10.200.0.2/32", "endpoint": "[2606:2800:220:1:248:1893:25c8:1946]:51820"}
            rc, _, stderr, calls = invoke(valid_v6)
            assert rc == 0 and stat.S_IMODE(os.lstat(conf_path).st_mode) == 0o600, stderr.decode(errors="replace")
            assert_syncconf_clean(calls, read_regular(conf_path), exp_v6_i, exp_v6_p)

            baseline = read_regular(conf_path)
            for idx, bad in enumerate(build_bad_payloads(valid_cfg)):
                rc, _, _, calls = invoke(bad.encode("utf-8"))
                assert rc != 0 and not calls, (idx, rc, calls)
                assert read_regular(conf_path) == baseline and stat.S_IMODE(os.lstat(conf_path).st_mode) == 0o600

            rc, _, _, calls = invoke(valid_cfg, conf_override=os.path.join(etc_dir, "..", "etc", "wg0.conf"))
            assert rc != 0 and not calls and read_regular(conf_path) == baseline and stat.S_IMODE(os.lstat(conf_path).st_mode) == 0o600

            decoy_target = os.path.join(decoy_dir, "decoy.txt")
            write_new_file(decoy_target, b"untouched", mode=0o644, uid=demo_pw.pw_uid, gid=demo_pw.pw_gid)
            os.unlink(conf_path)
            os.symlink(decoy_target, conf_path)
            rc, _, _, calls = invoke(valid_cfg)
            assert rc != 0 and not calls and read_regular(decoy_target) == b"untouched" and not rpc_errors
        finally:
            stop_event.set()
            server.close()
            thread.join(timeout=2.0)


def port_spec_matches(spec, target_port):
    for item in spec.split(","):
        item = item.strip()
        assert item, f"empty port spec in {spec!r}"
        if ":" in item:
            lo_s, hi_s = item.split(":", 1)
            assert (not lo_s or (lo_s.isascii() and lo_s.isdigit())) and (not hi_s or (hi_s.isascii() and hi_s.isdigit())), spec
            lo, hi = (int(lo_s, 10) if lo_s else 0), (int(hi_s, 10) if hi_s else 65535)
            assert 0 <= lo <= hi <= 65535, spec
            if lo <= target_port <= hi:
                return True
        else:
            assert item.isascii() and item.isdigit(), spec
            if int(item, 10) == target_port:
                return True
    return False


def exact_port(spec, target_port):
    return spec in (str(target_port), f"{target_port}:{target_port}")


def proto_matches(proto, want):
    return proto is None or proto == "all" or proto == want


def parse_src_v4_nets(src):
    if src is None:
        return [ANY_V4]
    nets = []
    for item in src.split(","):
        tok = item.strip()
        assert tok, f"empty source network in {src!r}"
        if tok.lower() == "any":
            nets.append(ANY_V4)
            continue
        try:
            nets.append(ipaddress.IPv4Network(tok, strict=False))
        except ValueError as exc:
            raise AssertionError(f"invalid IPv4 source network {tok!r} in {src!r}") from exc
    return nets


def is_any_src_v4(src):
    return ANY_V4 in ipaddress.collapse_addresses(parse_src_v4_nets(src))


def src_overlaps_lan(src):
    return any(net.overlaps(LAN_SSH_NET) for net in parse_src_v4_nets(src))


def normalize_tokens(toks):
    out = []
    for tok in toks:
        out.extend(tok.split("=", 1) if tok.startswith("--") and "=" in tok else [tok])
    return out


def parse_rule_flags(args, line):
    assert "!" not in args and not any(t.startswith("!") for t in args), f"negated firewall rule not allowed: {line}"
    flags, i = {}, 0
    while i < len(args):
        tok = args[i]
        assert tok in FLAG_ALIASES, f"unexpected firewall flag {tok!r}: {line}"
        key = FLAG_ALIASES[tok]
        assert key not in flags and i + 1 < len(args), f"bad firewall flag {tok!r}: {line}"
        flags[key] = args[i + 1]
        i += 2
    if "proto" in flags:
        p = flags["proto"].lower()
        if p in KNOWN_PROTOS:
            flags["proto"] = p
        elif re.fullmatch(r"0[xX][0-9a-fA-F]+|0[oO][0-7]+|0[bB][01]+|[0-9]+", p):
            try:
                num = int(p, 0)
            except ValueError as exc:
                raise AssertionError(f"invalid numeric protocol {p!r}: {line}") from exc
            assert num in NUM_PROTO_MAP, f"unsupported numeric protocol {p!r}: {line}"
            flags["proto"] = NUM_PROTO_MAP[num]
        else:
            raise AssertionError(f"unsupported protocol {p!r}: {line}")
    return flags


def check_ufw_rules(read_regular):
    raw = read_regular("/etc/ufw/user.rules.mock").decode("utf-8")
    in_filter = saw_filter = saw_commit = default_drop = ssh_lan = wg_allow = False
    widened_wg_nets = []
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if not in_filter:
            assert s == "*filter" and not saw_filter, f"unexpected line outside *filter: {s}"
            in_filter = saw_filter = True
            continue
        if s == "COMMIT":
            in_filter, saw_commit = False, True
            continue
        if s.startswith(":"):
            assert re.fullmatch(r":[A-Za-z0-9_-]+\s+-\s+\[0:0\]", s), f"bad chain declaration: {s}"
            continue
        toks = normalize_tokens(shlex.split(s))
        assert toks and "!" not in toks, f"bad firewall rule: {s}"
        if toks[0] in ("-P", "--policy"):
            assert len(toks) == 3, f"bad policy line: {s}"
            chain, policy = toks[1], toks[2].upper()
            if chain == "INPUT":
                assert policy == "DROP" and not default_drop, f"invalid INPUT policy: {s}"
                default_drop = True
            else:
                assert policy in ("DROP", "REJECT") or (chain == "OUTPUT" and policy == "ACCEPT"), s
            continue
        assert toks[0] in ("-A", "--append") and len(toks) >= 2 and ("-j" in toks or "--jump" in toks), s
        chain = toks[1]
        assert chain in ("ufw-user-input", "ufw-user-output"), f"unexpected chain rule: {s}"
        flags = parse_rule_flags(toks[2:], s)
        assert "jump" in flags and flags["jump"] in KNOWN_JUMPS, f"unknown jump target: {s}"
        if chain != "ufw-user-input":
            continue
        target, proto, dport, src = flags["jump"], flags.get("proto"), flags.get("dport"), flags.get("src")
        constrained = any(k in flags for k in ("dst", "in_if", "out_if", "sport", "match"))
        if target == "ACCEPT" and (proto is None or proto == "all") and dport is None and is_any_src_v4(src):
            raise AssertionError(f"blanket ACCEPT rule added: {s}")
        if target in ("DROP", "REJECT", "RETURN"):
            if proto_matches(proto, "udp") and (dport is None or port_spec_matches(dport, 51820)):
                raise AssertionError(f"51820/udp blocked: {s}")
            if proto_matches(proto, "tcp") and (dport is None or port_spec_matches(dport, 22)) and src_overlaps_lan(src):
                raise AssertionError(f"192.168.50.0/24:22/tcp blocked: {s}")
        if target == "ACCEPT" and proto_matches(proto, "udp") and (dport is None or port_spec_matches(dport, 51820)):
            assert proto == "udp" and dport is not None and not constrained, f"51820/udp rule invalid: {s}"
            nets = parse_src_v4_nets(src)
            if ANY_V4 in ipaddress.collapse_addresses(nets):
                assert exact_port(dport, 51820), f"51820/udp port widened: {s}"
                wg_allow = True
            elif not exact_port(dport, 51820):
                widened_wg_nets.extend(nets)
        if target == "ACCEPT" and proto_matches(proto, "tcp") and (dport is None or port_spec_matches(dport, 22)):
            assert proto == "tcp" and dport is not None and exact_port(dport, 22) and src == "192.168.50.0/24" and not constrained, s
            ssh_lan = True
    assert ANY_V4 not in ipaddress.collapse_addresses(widened_wg_nets), "51820/udp port widened across rules"
    assert saw_filter and saw_commit and not in_filter and default_drop and ssh_lan and wg_allow
