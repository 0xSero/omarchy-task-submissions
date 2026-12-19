import ipaddress
import math
import selectors
import socket
import struct
import time

STUN_MAGIC_COOKIE = 0x2112A442
STUN_BINDING_RESPONSE = 0x0101
ATTR_MAPPED_ADDRESS = 0x0001
ATTR_XOR_MAPPED_ADDRESS = 0x0020
MAX_SOCKETS_CAP = 256


def parse_stun_binding_response(packet, expected_txid):
    if not isinstance(packet, (bytes, bytearray)) or len(packet) < 20:
        raise ValueError("packet too short")
    if not isinstance(expected_txid, (bytes, bytearray)) or len(expected_txid) != 12:
        raise ValueError("expected_txid must be 12 bytes")
    msg_type, msg_len, cookie = struct.unpack("!HHI", packet[:8])
    if msg_type != STUN_BINDING_RESPONSE:
        raise ValueError("unexpected STUN message type")
    if cookie != STUN_MAGIC_COOKIE:
        raise ValueError("invalid STUN magic cookie")
    if msg_len % 4 != 0 or 20 + msg_len != len(packet):
        raise ValueError("invalid STUN message length")
    if bytes(packet[8:20]) != bytes(expected_txid):
        raise ValueError("mismatched transaction id")

    offset = 20
    end = 20 + msg_len
    mapped = None
    xor_mapped = None
    cookie_bytes = struct.pack("!I", STUN_MAGIC_COOKIE)

    while offset < end:
        if offset + 4 > end:
            raise ValueError("truncated STUN attribute header")
        attr_type, attr_len = struct.unpack("!HH", packet[offset:offset + 4])
        val_start = offset + 4
        val_end = val_start + attr_len
        padded_len = (attr_len + 3) & ~3
        if val_end > end or offset + 4 + padded_len > end:
            raise ValueError("truncated STUN attribute value")
        val = packet[val_start:val_end]
        if attr_type == ATTR_XOR_MAPPED_ADDRESS:
            if attr_len < 4:
                raise ValueError("truncated XOR-MAPPED-ADDRESS")
            family = val[1]
            if family == 0x01:
                if attr_len != 8:
                    raise ValueError("invalid IPv4 XOR-MAPPED-ADDRESS length")
                xport = struct.unpack("!H", val[2:4])[0]
                port = xport ^ (STUN_MAGIC_COOKIE >> 16)
                ip_bytes = bytes(a ^ b for a, b in zip(val[4:8], cookie_bytes))
                xor_mapped = (str(ipaddress.IPv4Address(ip_bytes)), port)
            elif family == 0x02:
                if attr_len != 20:
                    raise ValueError("invalid IPv6 XOR-MAPPED-ADDRESS length")
            else:
                raise ValueError("invalid XOR-MAPPED-ADDRESS family")
        elif attr_type == ATTR_MAPPED_ADDRESS:
            if attr_len < 4:
                raise ValueError("truncated MAPPED-ADDRESS")
            family = val[1]
            if family == 0x01:
                if attr_len != 8:
                    raise ValueError("invalid IPv4 MAPPED-ADDRESS length")
                port = struct.unpack("!H", val[2:4])[0]
                mapped = (str(ipaddress.IPv4Address(val[4:8])), port)
            elif family == 0x02:
                if attr_len != 20:
                    raise ValueError("invalid IPv6 MAPPED-ADDRESS length")
            else:
                raise ValueError("invalid MAPPED-ADDRESS family")
        offset += 4 + padded_len

    result = xor_mapped if xor_mapped is not None else mapped
    if result is None:
        raise ValueError("no IPv4 mapped address attribute")
    return result


def udp_checksum_ipv4(src_ip, dst_ip, src_port, dst_port, payload):
    if (
        isinstance(src_port, bool)
        or isinstance(dst_port, bool)
        or not isinstance(src_port, int)
        or not isinstance(dst_port, int)
        or not (0 <= src_port <= 65535)
        or not (0 <= dst_port <= 65535)
    ):
        raise ValueError("port out of range")
    src_bytes = ipaddress.IPv4Address(src_ip).packed
    dst_bytes = ipaddress.IPv4Address(dst_ip).packed
    udp_len = 8 + len(payload)
    if udp_len > 0xFFFF:
        raise ValueError("UDP payload too large")
    pseudo = src_bytes + dst_bytes + struct.pack("!BBH", 0, 17, udp_len)
    udp_hdr = struct.pack("!HHHH", src_port, dst_port, udp_len, 0)
    data = pseudo + udp_hdr + bytes(payload)
    if len(data) % 2 == 1:
        data += b"\x00"
    total = 0
    for i in range(0, len(data), 2):
        total += (data[i] << 8) | data[i + 1]
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    checksum = (~total) & 0xFFFF
    return 0xFFFF if checksum == 0 else checksum


def parse_eth_ipv4_udp(frame):
    if not isinstance(frame, (bytes, bytearray)) or len(frame) < 42:
        raise ValueError("frame too short")
    eth_type = struct.unpack("!H", frame[12:14])[0]
    if eth_type != 0x0800:
        raise ValueError("not an IPv4 Ethernet frame")
    ip_start = 14
    ver_ihl = frame[ip_start]
    version = ver_ihl >> 4
    ihl = (ver_ihl & 0x0F) * 4
    if version != 4 or ihl < 20:
        raise ValueError("invalid IPv4 header length")
    if ip_start + ihl + 8 > len(frame):
        raise ValueError("truncated IPv4/UDP header")
    total_len = struct.unpack("!H", frame[ip_start + 2:ip_start + 4])[0]
    if total_len < ihl + 8 or ip_start + total_len > len(frame):
        raise ValueError("invalid IPv4 total length")
    if frame[ip_start + 9] != 17:
        raise ValueError("not a UDP packet")
    src_ip = str(ipaddress.IPv4Address(frame[ip_start + 12:ip_start + 16]))
    dst_ip = str(ipaddress.IPv4Address(frame[ip_start + 16:ip_start + 20]))
    udp_start = ip_start + ihl
    src_port, dst_port, udp_len = struct.unpack("!HHH", frame[udp_start:udp_start + 6])
    if udp_len < 8 or ihl + udp_len > total_len:
        raise ValueError("invalid UDP length")
    payload = bytes(frame[udp_start + 8:udp_start + udp_len])
    return {
        "src_ip": src_ip,
        "dst_ip": dst_ip,
        "src_port": src_port,
        "dst_port": dst_port,
        "payload": payload,
    }


def run_punch(bind_host, peer_ip, peer_ports, token, timeout=2.5, max_sockets=64):
    ports = [int(p) for p in peer_ports]
    if (
        not ports
        or isinstance(max_sockets, bool)
        or not isinstance(max_sockets, (int, float))
        or not math.isfinite(max_sockets)
        or max_sockets <= 0
        or isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or timeout <= 0
    ):
        return None
    syn_msg = b"PUNCH:" + bytes(token)
    ack_msg = b"PUNCH-ACK:" + bytes(token)
    sel = selectors.DefaultSelector()
    sockets = []
    deadline = time.monotonic() + timeout
    try:
        count = min(max(1, int(max_sockets)), MAX_SOCKETS_CAP)
        for _ in range(count):
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sockets.append(sock)
            sock.bind((bind_host, 0))
            sock.setblocking(False)
            sel.register(sock, selectors.EVENT_READ)

        def spray():
            for idx, sock in enumerate(sockets):
                target_port = ports[idx % len(ports)]
                sock.sendto(syn_msg, (peer_ip, target_port))
            if len(ports) > len(sockets):
                for idx, port in enumerate(ports[len(sockets):]):
                    sock = sockets[idx % len(sockets)]
                    sock.sendto(syn_msg, (peer_ip, port))

        next_spray = 0.0
        while True:
            now = time.monotonic()
            if now >= deadline:
                return None
            if now >= next_spray:
                spray()
                next_spray = now + 0.12
            wait = min(0.05, deadline - now)
            for key, _ in sel.select(timeout=wait):
                sock = key.fileobj
                while True:
                    try:
                        data, addr = sock.recvfrom(2048)
                    except BlockingIOError:
                        break
                    if addr[0] != peer_ip:
                        continue
                    if data == ack_msg:
                        return addr
                    if data == syn_msg:
                        sock.sendto(ack_msg, addr)
                        return addr
    finally:
        sel.close()
        for sock in sockets:
            sock.close()
