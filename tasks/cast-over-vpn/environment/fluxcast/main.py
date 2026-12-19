"""
FluxCast - stream your Linux desktop to a Smart TV.

Usage:
    python3 main.py --protocol cast [OPTIONS]

Cast options:
    --host IP                IP address advertised to the TV in the stream URL
                             (default: auto-detect this machine's LAN IP)
    --port PORT              HTTP server port for the stream (default: 8080)
    --tv-ip IP               Connect to this Chromecast directly (skip discovery)
    --device-name NAME       Pick a discovered Chromecast by its friendly name
    --discover-timeout SECS  mDNS discovery timeout (default: 5)
    --transport hls|ts       Stream container (default: hls)
"""

import argparse
import sys

import castlib
import netsim
from server import StreamServer, content_type_for


def get_local_ip() -> str:
    # Equivalent of socket(AF_INET, SOCK_DGRAM).connect(("8.8.8.8", 80)) followed
    # by getsockname(): no packet is sent, the kernel just picks a source address.
    try:
        return netsim.udp_source_address("8.8.8.8")
    except OSError:
        return "127.0.0.1"


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="FluxCast - stream your Linux desktop to a Smart TV")
    p.add_argument("--protocol", default="cast", choices=["cast"],
                   help="streaming protocol (only 'cast' is available in this build)")
    p.add_argument("--host", default=None, help="IP address advertised to the TV")
    p.add_argument("--port", type=int, default=8080, help="HTTP server port (default: 8080)")
    p.add_argument("--tv-ip", default=None, dest="tv_ip", help="Chromecast IP (skip discovery)")
    p.add_argument("--device-name", default=None, dest="device_name", help="Chromecast friendly name")
    p.add_argument("--discover-timeout", type=int, default=5, dest="discover_timeout")
    p.add_argument("--transport", default="hls", choices=["hls", "ts"])
    return p.parse_args(argv)


def pick_device(args):
    if args.tv_ip:
        return castlib.connect_by_ip(args.tv_ip)
    print(f"Discovering Chromecast devices ({args.discover_timeout}s)...")
    devices = castlib.discover(timeout=args.discover_timeout)
    if args.device_name:
        devices = [d for d in devices if d.name == args.device_name]
    if not devices:
        sys.exit("No Chromecast devices found.")
    for d in devices:
        print(f"  found {d.name} ({d.host}, {d.model})")
    return devices[0]


def main(argv=None) -> int:
    args = parse_args(argv)

    host = args.host or get_local_ip()
    server = StreamServer(port=args.port, transport=args.transport)
    server.start()
    url = server.stream_url(host)
    print(f"Stream server listening on 0.0.0.0:{args.port}")

    tv = pick_device(args)
    tv.wait()
    tv.media_controller.play_media(url, content_type_for(args.transport))

    print(f"Casting to {tv.name} ({tv.host})")
    print(f"  stream: {url}")
    print("Status: CASTING - press Ctrl+C to stop")
    return 0


if __name__ == "__main__":
    sys.exit(main())
