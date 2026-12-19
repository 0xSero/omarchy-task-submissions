#!/bin/bash
# Reference fix for both stacked faults.
set -eu

# 1. Advertise the address of the route that actually reaches the TV, not the
#    source address of the preferred default route (the VPN tunnel). That
#    needs the TV's address, so pick the device before building the URL.
python3 - <<'PY'
from pathlib import Path

p = Path("/app/fluxcast/main.py")
src = p.read_text()

old_ip = src[src.index("def get_local_ip()"):src.index("def parse_args(")]
new_ip = '''def get_local_ip(target: str = "8.8.8.8") -> str:
    # Equivalent of socket(AF_INET, SOCK_DGRAM).connect((target, 80)) followed
    # by getsockname(): the kernel picks the source address of the route it
    # would use for `target`. Ask about the TV itself, not an internet host:
    # with a VPN up the default route is the tunnel, whose address the TV
    # cannot reach, while the TV's own subnet is routed via the LAN NIC.
    try:
        return netsim.udp_source_address(target)
    except OSError:
        return "127.0.0.1"


'''
src = src.replace(old_ip, new_ip)

old_main = '''    host = args.host or get_local_ip()
    server = StreamServer(port=args.port, transport=args.transport)
    server.start()
    url = server.stream_url(host)
    print(f"Stream server listening on 0.0.0.0:{args.port}")

    tv = pick_device(args)
    tv.wait()
'''
new_main = '''    tv = pick_device(args)
    tv.wait()

    host = args.host or get_local_ip(tv.host)
    server = StreamServer(port=args.port, transport=args.transport)
    server.start()
    url = server.stream_url(host)
    print(f"Stream server listening on 0.0.0.0:{args.port}")
'''
assert old_main in src
src = src.replace(old_main, new_main)
p.write_text(src)
PY

# 2. ufw's default-deny inbound policy drops the TV's connection back to the
#    stream port. Allow it from the home LAN only.
ufw allow from 192.168.50.0/24 to any port 8080 proto tcp comment 'FluxCast stream'
