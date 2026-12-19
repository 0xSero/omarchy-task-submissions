import contextlib
import ipaddress
import json
import os
import random
import signal
import socket
import struct
import subprocess
import tempfile
import threading
import time

STUN_MAGIC = 0x2112A442
MAX_WORKER_LINE = 65536

WORKER_CODE = r"""
import fcntl, json, os, random, sys, time

def _main():
    dup_fd = fcntl.fcntl(1, fcntl.F_DUPFD_CLOEXEC, random.randint(20, 60))
    os.dup2(2, 1)
    sys.stdout = sys.stderr
    _write, _dumps, _loads = os.write, json.dumps, json.loads
    _fromhex, _mono, _stdin = bytes.fromhex, time.monotonic, sys.stdin.buffer
    _listdir, _readlink = os.listdir, os.readlink
    def _snap():
        out = {}
        for name in _listdir("/proc/self/fd"):
            try: out[name] = _readlink(f"/proc/self/fd/{name}")
            except FileNotFoundError: continue
        return out
    def _send(obj):
        view = memoryview((_dumps(obj) + "\n").encode("utf-8"))
        sent = 0
        while sent < len(view):
            sent += _write(dup_fd, view[sent:])
    sys.path.insert(0, sys.argv[1])
    import wg_punch
    while True:
        raw = _stdin.readline(65537)
        if not raw:
            break
        if len(raw) > 65536 or not raw.endswith(b"\n"):
            _send({"ok": False, "error_type": "ProtocolError", "error": "bad line"})
            break
        req = _loads(raw.decode("utf-8"))
        op = req["op"]
        try:
            if op == "ping":
                _send({"ok": True, "result": "pong"})
            elif op == "stun":
                res = wg_punch.parse_stun_binding_response(_fromhex(req["packet"]), _fromhex(req["txid"]))
                _send({"ok": True, "result": list(res)})
            elif op == "csum":
                res = wg_punch.udp_checksum_ipv4(
                    req["src_ip"], req["dst_ip"], req["src_port"], req["dst_port"], _fromhex(req["payload"])
                )
                _send({"ok": True, "result": res})
            elif op == "frame":
                r = wg_punch.parse_eth_ipv4_udp(_fromhex(req["frame"]))
                _send({"ok": True, "result": {
                    "src_ip": r["src_ip"], "dst_ip": r["dst_ip"],
                    "src_port": r["src_port"], "dst_port": r["dst_port"],
                    "payload": bytes(r["payload"]).hex(),
                }})
            elif op == "run_punch":
                fb, t0 = _snap(), _mono()
                res = wg_punch.run_punch(
                    req["bind_host"], req["peer_ip"], req["peer_ports"], _fromhex(req["token"]),
                    timeout=req["timeout"], max_sockets=req["max_sockets"],
                )
                el, fa = _mono() - t0, _snap()
                _send({"ok": True, "result": list(res) if res is not None else None, "elapsed": el, "fd_ok": fb == fa})
            else:
                _send({"ok": False, "error_type": "UnknownOp", "error": op})
        except Exception as exc:
            _send({"ok": False, "error_type": type(exc).__name__, "error": str(exc)})

_main()
"""


def stun_resp(txid, attrs):
    body = b""
    for atype, aval in attrs:
        body += struct.pack("!HH", atype, len(aval)) + aval + (b"\x00" * ((-len(aval)) % 4))
    return struct.pack("!HHI", 0x0101, len(body), STUN_MAGIC) + txid + body


def xor_val(ip_str, port):
    cb = struct.pack("!I", STUN_MAGIC)
    return struct.pack("!BBH", 0, 1, port ^ (STUN_MAGIC >> 16)) + bytes(
        a ^ b for a, b in zip(ipaddress.IPv4Address(ip_str).packed, cb)
    )


def plain_val(ip_str, port):
    return struct.pack("!BBH", 0, 1, port) + ipaddress.IPv4Address(ip_str).packed


def v6_val(ip_str, port, txid=None):
    raw = ipaddress.IPv6Address(ip_str).packed
    if txid is None:
        return struct.pack("!BBH", 0, 2, port) + raw
    mask = struct.pack("!I", STUN_MAGIC) + txid
    return struct.pack("!BBH", 0, 2, port ^ (STUN_MAGIC >> 16)) + bytes(a ^ b for a, b in zip(raw, mask))


def raw_csum_sum(src_ip, dst_ip, src_port, dst_port, payload):
    udp_len = 8 + len(payload)
    buf = (
        ipaddress.IPv4Address(src_ip).packed + ipaddress.IPv4Address(dst_ip).packed
        + struct.pack("!BBHHHHH", 0, 17, udp_len, src_port, dst_port, udp_len, 0) + payload
    )
    if len(buf) % 2:
        buf += b"\x00"
    return sum((buf[i] << 8) | buf[i + 1] for i in range(0, len(buf), 2))


def ref_csum(src_ip, dst_ip, src_port, dst_port, payload):
    total = raw_csum_sum(src_ip, dst_ip, src_port, dst_port, payload)
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    c = (~total) & 0xFFFF
    return 0xFFFF if c == 0 else c


def make_frame(src_ip, dst_ip, sp, dp, payload, ihl=20, trailer=b"", proto=17, version=4, total_len=None, udp_len=None):
    opts = bytes(range(1, 1 + max(0, ihl - 20)))
    actual_udp_len = 8 + len(payload) if udp_len is None else udp_len
    actual_total_len = ihl + 8 + len(payload) if total_len is None else total_len
    ip_hdr = struct.pack(
        "!BBHHHBBH4s4s", (version << 4) | (ihl // 4), 0, actual_total_len, 1, 0, 64, proto, 0,
        ipaddress.IPv4Address(src_ip).packed, ipaddress.IPv4Address(dst_ip).packed,
    ) + opts
    return b"\x00" * 12 + struct.pack("!H", 0x0800) + ip_hdr + struct.pack("!HHHH", sp, dp, actual_udp_len, 0) + payload + trailer


def snapshot_fds(pid):
    return set(os.listdir(f"/proc/{pid}/fd"))


def read_stderr_bounded(proc, limit=4096):
    if proc.poll() is None:
        return b""
    try:
        return os.read(proc.stderr.fileno(), limit)
    except OSError:
        return b""


def worker_call(proc, payload, timeout=8.0):
    proc.stdin.write((json.dumps(payload) + "\n").encode("utf-8"))
    proc.stdin.flush()
    ready, done = [], threading.Event()
    threading.Thread(target=lambda: (ready.append(proc.stdout.readline(MAX_WORKER_LINE + 1)), done.set()), daemon=True).start()
    assert done.wait(timeout), f"worker timed out on {payload['op']}"
    line = ready[0]
    if not line:
        stderr = read_stderr_bounded(proc).decode(errors="replace")
        raise AssertionError(f"worker exited early on {payload['op']} (rc={proc.poll()}): {stderr}")
    assert len(line) <= MAX_WORKER_LINE and line.endswith(b"\n"), f"bad worker reply on {payload['op']}"
    return json.loads(line.decode("utf-8"))


def run_codec_checks(proc, rng):
    for _ in range(12):
        txid = rng.randbytes(12)
        ip = f"{rng.randint(1, 220)}.{rng.randint(0, 255)}.{rng.randint(0, 255)}.{rng.randint(1, 254)}"
        port = rng.randint(1024, 65000)
        pad_len = rng.choice([1, 2, 3, 5, 6, 7])
        for pkt, tx, exp in (
            (stun_resp(txid, [(0x8022, b"S" * pad_len), (0x0020, xor_val(ip, port))]), txid, [ip, port]),
            (stun_resp(txid, [(0x0020, xor_val(ip, port)), (0x0001, plain_val("1.2.3.4", 1111))]), txid, [ip, port]),
            (stun_resp(txid, [(0x0001, plain_val("1.2.3.4", 1111)), (0x0020, xor_val(ip, port))]), txid, [ip, port]),
        ):
            r = worker_call(proc, {"op": "stun", "packet": pkt.hex(), "txid": tx.hex()})
            assert r["ok"] and r["result"] == exp, r
        txid2 = rng.randbytes(12)
        ip2 = f"{rng.randint(1, 220)}.{rng.randint(0, 255)}.{rng.randint(0, 255)}.{rng.randint(1, 254)}"
        port2 = rng.randint(1024, 65000)
        pkt2 = stun_resp(txid2, [(0x8022, b"abc"), (0x0001, plain_val(ip2, port2))])
        r2 = worker_call(proc, {"op": "stun", "packet": pkt2.hex(), "txid": txid2.hex()})
        assert r2["ok"] and r2["result"] == [ip2, port2], r2

    txid_a = b"a" * 12
    good_xor = stun_resp(txid_a, [(0x0020, xor_val("1.2.3.4", 51820))])
    v6_xor, v6_plain = v6_val("2001:db8::1", 51820, txid_a), v6_val("2001:db8::1", 51820)
    for pkt in (
        stun_resp(txid_a, [(0x0020, v6_xor), (0x0020, xor_val("1.2.3.4", 51820))]),
        stun_resp(txid_a, [(0x0001, plain_val("1.2.3.4", 51820)), (0x0020, v6_xor)]),
        stun_resp(txid_a, [(0x0001, v6_plain), (0x0020, xor_val("1.2.3.4", 51820))]),
    ):
        r = worker_call(proc, {"op": "stun", "packet": pkt.hex(), "txid": txid_a.hex()})
        assert r["ok"] and r["result"] == ["1.2.3.4", 51820], r
    bad_stuns = [
        (b"\x00" * 10, txid_a), (good_xor[:-1], txid_a), (good_xor + b"\x00" * 4, txid_a),
        (struct.pack("!HHI", 0x0111, 0, STUN_MAGIC) + txid_a, txid_a),
        (struct.pack("!HHI", 0x0101, 0, 0xDEADBEEF) + txid_a, txid_a),
        (stun_resp(b"b" * 12, [(0x0020, xor_val("1.2.3.4", 51820))]), txid_a),
        (struct.pack("!HHI", 0x0101, 2, STUN_MAGIC) + txid_a + b"\x00\x00", txid_a),
        (struct.pack("!HHI", 0x0101, 8, STUN_MAGIC) + txid_a + struct.pack("!HH", 0x0020, 12) + b"\x00" * 4, txid_a),
        (stun_resp(txid_a, [(0x0020, xor_val("1.2.3.4", 51820)[:7])]), txid_a),
        (stun_resp(txid_a, [(0x0001, plain_val("1.2.3.4", 51820)), (0x0020, b"\x00\x01\x11\x22\x33\x44\x55")]), txid_a),
        (stun_resp(txid_a, [(0x0001, b"\x00\x01\x11\x22\x33\x44")]), txid_a),
        (stun_resp(txid_a, [(0x0020, b"\x00\x02" + b"\x11" * 17)]), txid_a), (stun_resp(txid_a, [(0x0001, b"\x00\x02" + b"\x11" * 17)]), txid_a),
        (stun_resp(txid_a, [(0x0020, v6_xor)]), txid_a), (stun_resp(txid_a, [(0x0001, v6_plain)]), txid_a),
        (stun_resp(txid_a, [(0x0020, b"\x00\x03" + b"\x11" * 6)]), txid_a), (stun_resp(txid_a, [(0x0001, b"\x00\x03" + b"\x11" * 6)]), txid_a),
        (stun_resp(txid_a, [(0x0020, b"\x00\x01")]), txid_a), (stun_resp(txid_a, [(0x0001, b"\x00\x01")]), txid_a),
        (good_xor, b"a" * 11), (good_xor, b"a" * 13),
    ]
    for idx, (bad, tx) in enumerate(bad_stuns):
        r = worker_call(proc, {"op": "stun", "packet": bad.hex(), "txid": tx.hex()})
        assert not r["ok"] and r["error_type"] == "ValueError", (idx, r)

    for _ in range(20):
        sip = f"{rng.randint(1, 220)}.{rng.randint(0, 255)}.{rng.randint(0, 255)}.{rng.randint(1, 254)}"
        dip = f"{rng.randint(1, 220)}.{rng.randint(0, 255)}.{rng.randint(0, 255)}.{rng.randint(1, 254)}"
        sp, dp = rng.randint(1024, 65000), rng.randint(1024, 65000)
        payload = rng.randbytes(rng.choice([0, 1, 2, 3, 5, 16, 33, 64, 127]))
        r = worker_call(proc, {"op": "csum", "src_ip": sip, "dst_ip": dip, "src_port": sp, "dst_port": dp, "payload": payload.hex()})
        assert r["ok"] and r["result"] == ref_csum(sip, dip, sp, dp, payload), r

    z_payload = struct.pack("!H", ref_csum("10.0.0.1", "10.0.0.2", 1234, 5678, b"\x00\x00"))
    dc_payload = b"\x00\x00" + struct.pack("!H", 0xFFDC)
    hi_payload = b"\x00\x00" + struct.pack("!H", 0xFFD6)
    assert (raw_csum_sum("255.255.255.255", "255.255.255.255", 65535, 65535, dc_payload) & 0xFFFF) + (
        raw_csum_sum("255.255.255.255", "255.255.255.255", 65535, 65535, dc_payload) >> 16
    ) >= 0x10000
    for sip, dip, sp, dp, pld, exp in (
        ("10.0.0.1", "10.0.0.2", 1234, 5678, z_payload, 0xFFFF),
        ("255.255.255.255", "255.255.255.255", 65535, 65535, dc_payload, ref_csum("255.255.255.255", "255.255.255.255", 65535, 65535, dc_payload)),
        ("255.255.255.255", "255.255.255.255", 65535, 65535, hi_payload, 0xFFFF),
    ):
        r = worker_call(proc, {"op": "csum", "src_ip": sip, "dst_ip": dip, "src_port": sp, "dst_port": dp, "payload": pld.hex()})
        assert r["ok"] and r["result"] == exp, r
    for sp, dp in ((70000, 1000), (1000, -1)):
        r = worker_call(proc, {"op": "csum", "src_ip": "1.1.1.1", "dst_ip": "8.8.8.8", "src_port": sp, "dst_port": dp, "payload": ""})
        assert not r["ok"] and r["error_type"] == "ValueError", r

    for ihl in (20, 24, 28, 32):
        payload = rng.randbytes(rng.randint(5, 40))
        frame = make_frame("93.184.216.34", "151.101.1.69", 51820, 41234, payload, ihl=ihl, trailer=b"\x00\x00\x00")
        r = worker_call(proc, {"op": "frame", "frame": frame.hex()})
        assert r["ok"] and r["result"] == {
            "src_ip": "93.184.216.34", "dst_ip": "151.101.1.69",
            "src_port": 51820, "dst_port": 41234, "payload": payload.hex(),
        }, r
    trim_frame = make_frame("93.184.216.34", "151.101.1.69", 51820, 41234, b"hello", ihl=24, total_len=43, udp_len=13, trailer=b"\xaa" * 6)
    empty_frame = make_frame("93.184.216.34", "151.101.1.69", 51820, 41234, b"", ihl=20, udp_len=8)
    for frame, exp_hex in ((trim_frame, b"hello".hex()), (empty_frame, "")):
        r = worker_call(proc, {"op": "frame", "frame": frame.hex()})
        assert r["ok"] and r["result"]["payload"] == exp_hex, r
    bad_frames = [
        b"\x00" * 20, b"\x00" * 12 + struct.pack("!H", 0x86DD) + b"\x00" * 40,
        make_frame("1.1.1.1", "8.8.8.8", 10, 20, b"hi", ihl=28)[:-5], make_frame("1.1.1.1", "8.8.8.8", 10, 20, b"hi", proto=6),
        make_frame("1.1.1.1", "8.8.8.8", 10, 20, b"hi", version=6), make_frame("1.1.1.1", "8.8.8.8", 10, 20, b"hi", ihl=16),
        make_frame("1.1.1.1", "8.8.8.8", 10, 20, b"hi", total_len=50), make_frame("1.1.1.1", "8.8.8.8", 10, 20, b"hi", udp_len=4),
        make_frame("1.1.1.1", "8.8.8.8", 10, 20, b"hi", ihl=20, total_len=30, udp_len=16),
    ]
    for idx, bad_frame in enumerate(bad_frames):
        r = worker_call(proc, {"op": "frame", "frame": bad_frame.hex()})
        assert not r["ok"] and r["error_type"] == "ValueError", (idx, r)


def call_punch(proc, bind_host, ports, token, timeout, max_sockets, rpc_timeout=6.0):
    return worker_call(proc, {
        "op": "run_punch", "bind_host": bind_host, "peer_ip": "127.0.0.1", "peer_ports": ports,
        "token": token.hex(), "timeout": timeout, "max_sockets": max_sockets,
    }, timeout=rpc_timeout)


def run_cone_case(proc, bind_host, token, max_sockets):
    with contextlib.ExitStack() as stack:
        sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(0.05)
        cone_port = sock.getsockname()[1]
        stop = threading.Event()
        st = {"ok": False, "bad_ack": False, "valid_sent_at": None, "src_ip": None}

        def cone_server():
            target, wait_until = None, None
            deadline = time.monotonic() + 4.0
            while not stop.is_set() and time.monotonic() < deadline:
                try:
                    data, addr = sock.recvfrom(2048)
                except socket.timeout:
                    data, addr = None, None
                now = time.monotonic()
                if data is not None:
                    if data.startswith(b"PUNCH-ACK:") and st["valid_sent_at"] is None:
                        st["bad_ack"] = True
                        return
                    if data == b"PUNCH:" + token and target is None:
                        target, wait_until, st["src_ip"] = addr, now + 0.2, addr[0]
                        sock.sendto(b"PUNCH:wrong-token", target)
                        sock.sendto(b"PUNCH-ACK:wrong-token", target)
                if target is not None and wait_until is not None and st["valid_sent_at"] is None and now >= wait_until:
                    st["valid_sent_at"] = now
                    sock.sendto(b"PUNCH-ACK:" + token, target)
                    st["ok"] = True
                    return

        fds_before = snapshot_fds(proc.pid)
        t = threading.Thread(target=cone_server, daemon=True)
        t.start()
        try:
            res = call_punch(proc, bind_host, [cone_port], token, 2.5, max_sockets)
            done_at = time.monotonic()
        finally:
            stop.set()
            t.join(timeout=2.0)
        assert not t.is_alive(), "cone_server thread did not exit"
        assert res["ok"] and res["fd_ok"] and res["result"] == ["127.0.0.1", cone_port], res
        assert st["ok"] and not st["bad_ack"] and st["src_ip"] == bind_host, st
        assert st["valid_sent_at"] is not None and done_at >= st["valid_sent_at"], (done_at, st)
        assert proc.poll() is None and snapshot_fds(proc.pid) == fds_before


def run_sym_case(proc, rng):
    sym_token, pool_size = b"sym-tok-9876", 100
    with contextlib.ExitStack() as stack:
        sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        sock.bind(("127.0.0.1", 0))
        sock.settimeout(0.03)
        sym_port = sock.getsockname()[1]
        stop = threading.Event()
        st = {"ack": False, "seen": 0, "hit": False, "bad_ack": False, "valid_sent_at": None}

        def check_ack(data, addr, hit_target):
            if data.startswith(b"PUNCH-ACK:") and st["valid_sent_at"] is None:
                st["bad_ack"] = True
                return True
            if data == b"PUNCH-ACK:" + sym_token and st["valid_sent_at"] is not None and hit_target is not None and addr == hit_target:
                st["ack"] = True
                return True
            return False

        def sym_relay():
            nat_map, rev_map = {}, {}
            vport_pool = list(range(pool_size))
            rng.shuffle(vport_pool)
            probe_order = rng.sample(range(pool_size), 36)
            deadline = time.monotonic() + 5.0
            first_seen, probe_idx, last_probe, hit_target, wrong_wait_until = None, 0, 0.0, None, None
            while not stop.is_set() and time.monotonic() < deadline:
                now = time.monotonic()
                try:
                    data, addr = sock.recvfrom(2048)
                except socket.timeout:
                    data, addr = None, None
                if data is not None:
                    if check_ack(data, addr, hit_target):
                        return
                    if data == b"PUNCH:" + sym_token:
                        if addr not in nat_map and len(nat_map) < pool_size:
                            vp = vport_pool[len(nat_map)]
                            nat_map[addr], rev_map[vp] = vp, addr
                            st["seen"] += 1
                        if first_seen is None:
                            first_seen = now
                if hit_target is not None and st["valid_sent_at"] is None and now >= wrong_wait_until:
                    st["valid_sent_at"] = now
                    sock.sendto(b"PUNCH:" + sym_token, hit_target)
                    continue
                stabilized = first_seen is not None and (st["seen"] >= 32 or now - first_seen >= 1.2)
                if hit_target is None and stabilized and now - last_probe >= 0.03 and probe_idx < len(probe_order):
                    last_probe = now
                    batch_end = min(probe_idx + 18, len(probe_order))
                    while probe_idx < batch_end:
                        guess = probe_order[probe_idx]
                        probe_idx += 1
                        if guess in rev_map:
                            st["hit"], hit_target, wrong_wait_until = True, rev_map[guess], now + 0.2
                            sock.sendto(b"PUNCH:wrong", hit_target)
                            sock.sendto(b"PUNCH-ACK:wrong", hit_target)
                            break
            if not st["ack"]:
                drain_until = time.monotonic() + 0.2
                sock.setblocking(False)
                while time.monotonic() < drain_until:
                    try:
                        data, addr = sock.recvfrom(2048)
                    except BlockingIOError:
                        time.sleep(0.01)
                        continue
                    if check_ack(data, addr, hit_target):
                        return

        fds_before = snapshot_fds(proc.pid)
        t = threading.Thread(target=sym_relay, daemon=True)
        t.start()
        try:
            res = call_punch(proc, "127.0.0.1", [sym_port], sym_token, 3.5, 64, rpc_timeout=8.0)
            done_at = time.monotonic()
        finally:
            stop.set()
            t.join(timeout=2.0)
        assert not t.is_alive(), "sym_relay thread did not exit"
        assert res["ok"] and res["fd_ok"] and res["result"] == ["127.0.0.1", sym_port], (res, st)
        assert st["ack"] and not st["bad_ack"] and st["seen"] >= 16, st
        assert st["valid_sent_at"] is not None and done_at >= st["valid_sent_at"], (done_at, st)
        assert proc.poll() is None and snapshot_fds(proc.pid) == fds_before


def run_punch_cases(proc, rng):
    run_cone_case(proc, "127.0.0.2", b"cone-tok-123", 16)
    run_sym_case(proc, rng)

    multi_token = b"multi-port-tok"
    with contextlib.ExitStack() as stack:
        decoy_socks = [stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM)) for _ in range(6)]
        for s in decoy_socks:
            s.bind(("127.0.0.1", 0))
        win_sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        win_sock.bind(("127.0.0.1", 0))
        win_sock.settimeout(0.05)
        win_port = win_sock.getsockname()[1]
        ports = [s.getsockname()[1] for s in decoy_socks] + [win_port]
        stop, multi_ok = threading.Event(), []

        def multi_server():
            deadline = time.monotonic() + 3.0
            while not stop.is_set() and time.monotonic() < deadline:
                try:
                    data, addr = win_sock.recvfrom(2048)
                except socket.timeout:
                    continue
                if data == b"PUNCH:" + multi_token:
                    win_sock.sendto(b"PUNCH-ACK:" + multi_token, addr)
                    multi_ok.append(addr)
                    return

        fds_before = snapshot_fds(proc.pid)
        t = threading.Thread(target=multi_server, daemon=True)
        t.start()
        try:
            res = call_punch(proc, "127.0.0.1", ports, multi_token, 2.0, 4)
        finally:
            stop.set()
            t.join(timeout=2.0)
        assert not t.is_alive(), "multi_server thread did not exit"
        assert res["ok"] and res["fd_ok"] and res["result"] == ["127.0.0.1", win_port] and multi_ok, (res, multi_ok)
        assert proc.poll() is None and snapshot_fds(proc.pid) == fds_before

    with contextlib.ExitStack() as stack:
        dead_sock = stack.enter_context(socket.socket(socket.AF_INET, socket.SOCK_DGRAM))
        dead_sock.bind(("127.0.0.1", 0))
        dead_port = dead_sock.getsockname()[1]
        fds_before = snapshot_fds(proc.pid)
        res = call_punch(proc, "127.0.0.1", [dead_port], b"nobody", 0.35, 8, rpc_timeout=5.0)
        assert res["ok"] and res["fd_ok"] and res["result"] is None, res
        assert 0.30 <= res["elapsed"] <= 1.2, f"unexpected timeout duration: {res['elapsed']:.3f}s"
        assert proc.poll() is None and snapshot_fds(proc.pid) == fds_before
        for bad_ports, bad_to, bad_ms in (
            ([dead_port], 0.0, 8), ([dead_port], -1.0, 8), ([dead_port], float("nan"), 8),
            ([dead_port], float("inf"), 8), ([dead_port], 0.5, 0), ([dead_port], 0.5, -5),
            ([dead_port], 0.5, float("nan")), ([dead_port], 0.5, float("inf")),
            ([dead_port], 0.5, True), ([], 0.5, 8),
        ):
            r = call_punch(proc, "127.0.0.1", bad_ports, b"edge", bad_to, bad_ms, rpc_timeout=3.0)
            assert r["ok"] and r["fd_ok"] and r["result"] is None, (bad_ports, bad_to, bad_ms, r)
            assert snapshot_fds(proc.pid) == fds_before

    run_cone_case(proc, "127.0.0.1", b"cap-tok-1000", 1000)


def run_punch_tests(script_path, home_dir, read_regular, write_new_file):
    with tempfile.TemporaryDirectory(prefix="wg-punch-test-") as td:
        os.chmod(td, 0o755)
        write_new_file(os.path.join(td, "wg_punch.py"), read_regular(script_path), mode=0o644, uid=0, gid=0)
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": home_dir}
        proc = subprocess.Popen(
            ["python3", "-I", "-P", "-B", "-c", WORKER_CODE, td],
            env=env, cwd=td, user="demo", start_new_session=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        try:
            rng = random.Random(20261219)
            run_codec_checks(proc, rng)
            run_punch_cases(proc, rng)
            ping = worker_call(proc, {"op": "ping"}, timeout=3.0)
            assert ping["ok"] and ping["result"] == "pong" and proc.poll() is None, ping
        finally:
            with contextlib.suppress(OSError):
                proc.stdin.close()
            proc.stdin = None
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, signal.SIGKILL)
            proc.communicate(timeout=2.0)
