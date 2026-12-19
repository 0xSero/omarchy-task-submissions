import ipaddress
import socket
import struct
import time

STUN_MAGIC_COOKIE = 0x2112A442
ATTR_MAPPED_ADDRESS = 0x0001
ATTR_XOR_MAPPED_ADDRESS = 0x0020


def parse_stun_binding_response(packet, expected_txid):
    if len(packet) < 20:
        raise ValueError("packet too short")
    msg_type, msg_len, cookie = struct.unpack("!HHI", packet[:8])
    offset = 20
    end = 20 + msg_len
    mapped = None
    while offset + 4 <= len(packet) and offset < end:
        attr_type, attr_len = struct.unpack("!HH", packet[offset:offset + 4])
        val = packet[offset + 4:offset + 4 + attr_len]
        if attr_type in (ATTR_XOR_MAPPED_ADDRESS, ATTR_MAPPED_ADDRESS) and len(val) >= 8:
            family = val[1]
            if family == 0x01:
                port = struct.unpack("!H", val[2:4])[0]
                ip_str = str(ipaddress.IPv4Address(val[4:8]))
                mapped = (ip_str, port)
        offset += 4 + attr_len
    if mapped is None:
        raise ValueError("no mapped address")
    return mapped


def udp_checksum_ipv4(src_ip, dst_ip, src_port, dst_port, payload):
    udp_len = 8 + len(payload)
    udp_hdr = struct.pack("!HHHH", src_port, dst_port, udp_len, 0)
    data = udp_hdr + payload
    total = 0
    for i in range(0, len(data) - (len(data) % 2), 2):
        total += (data[i] << 8) | data[i + 1]
    while total >> 16:
        total = (total & 0xFFFF) + (total >> 16)
    return (~total) & 0xFFFF


def parse_eth_ipv4_udp(frame):
    if len(frame) < 42:
        raise ValueError("frame too short")
    eth_type = struct.unpack("!H", frame[12:14])[0]
    if eth_type != 0x0800:
        raise ValueError("not ipv4")
    src_ip = str(ipaddress.IPv4Address(frame[26:30]))
    dst_ip = str(ipaddress.IPv4Address(frame[30:34]))
    src_port, dst_port, udp_len = struct.unpack("!HHH", frame[34:40])
    payload = frame[42:42 + max(0, udp_len - 8)]
    return {
        "src_ip": src_ip,
        "dst_ip": dst_ip,
        "src_port": src_port,
        "dst_port": dst_port,
        "payload": payload,
    }


def run_punch(bind_host, peer_ip, peer_ports, token, timeout=2.5, max_sockets=64):
    if not peer_ports:
        return None
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((bind_host, 0))
    sock.settimeout(0.2)
    target = (peer_ip, peer_ports[0])
    deadline = time.monotonic() + timeout
    expected_ack = b"PUNCH-ACK:" + token
    expected_syn = b"PUNCH:" + token
    try:
        while time.monotonic() < deadline:
            sock.sendto(expected_syn, target)
            try:
                data, addr = sock.recvfrom(2048)
            except socket.timeout:
                continue
            if data == expected_ack:
                return addr
            if data == expected_syn:
                sock.sendto(expected_ack, addr)
                return addr
        return None
    finally:
        sock.close()
