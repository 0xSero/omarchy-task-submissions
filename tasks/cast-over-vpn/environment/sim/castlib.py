"""Simulated Chromecast (Cast) devices for this offline container.

A small subset of a pychromecast-style API:

    devices = castlib.discover(timeout=5)        # mDNS discovery
    cast = castlib.connect_by_ip("192.168.50.20")
    cast.wait()                                  # control channel, TCP 8009 (outbound)
    cast.media_controller.play_media(url, content_type)
    cast.media_controller.status                 # receiver-reported MediaStatus

Discovered devices come from /etc/castlib/devices.json (override with
$CASTLIB_DEVICES). Every LOAD request and receiver status is appended as a JSON
line to /var/log/castlib/cast.log (override with $CASTLIB_LOG).

The receiver behaves like a real TV: after LOAD it opens its own TCP
connection to the URL's host:port. That connection only succeeds if the host
is an address the TV can reach on its network segment and the laptop's
firewall accepts it; otherwise the receiver goes IDLE with idle_reason ERROR.
"""

import ipaddress
import json
import os
import random
import time
from urllib.parse import urlsplit

import netsim
import ufwsim

DEFAULT_DEVICES = "/etc/castlib/devices.json"
DEFAULT_LOG = "/var/log/castlib/cast.log"
UFW_LOG = "/var/log/ufw.log"


class CastError(Exception):
    pass


def _log(event):
    path = os.environ.get("CASTLIB_LOG") or DEFAULT_LOG
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        f.write(json.dumps(event) + "\n")


def _devices():
    path = os.environ.get("CASTLIB_DEVICES") or DEFAULT_DEVICES
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return []


class MediaStatus:
    def __init__(self, player_state="UNKNOWN", idle_reason=None, content_id=None):
        self.player_state = player_state
        self.idle_reason = idle_reason
        self.content_id = content_id

    def __repr__(self):
        return f"<MediaStatus {self.player_state} idle_reason={self.idle_reason}>"


class MediaController:
    def __init__(self, cast):
        self._cast = cast
        self.status = MediaStatus()

    def play_media(self, url, content_type, title="FluxCast"):
        if not self._cast._connected:
            raise CastError("not connected; call wait() first")
        _log({"event": "LOAD", "tv": self._cast.host, "name": self._cast.name,
              "url": url, "content_type": content_type, "time": time.time()})
        self.status = MediaStatus("BUFFERING", None, url)
        ok = _receiver_fetch(self._cast.host, url)
        self.status = MediaStatus("PLAYING", None, url) if ok else MediaStatus("IDLE", "ERROR", url)
        _log({"event": "MEDIA_STATUS", "tv": self._cast.host,
              "player_state": self.status.player_state, "idle_reason": self.status.idle_reason})

    def block_until_active(self, timeout=None):
        return True


class Chromecast:
    def __init__(self, host, name=None, port=8009, model="Chromecast built-in"):
        self.host = host
        self.name = name or host
        self.port = port
        self.model = model
        self._connected = False
        self.media_controller = MediaController(self)

    def wait(self, timeout=None):
        # Outbound control channel; outbound traffic is not filtered.
        try:
            netsim.route_get(self.host)
        except OSError as e:
            raise CastError(f"cannot reach {self.host}:{self.port}: {e.strerror}")
        self._connected = True
        _log({"event": "CONNECT", "tv": self.host, "name": self.name, "receiver_app": "Default Media Receiver"})

    def __repr__(self):
        return f"<Chromecast {self.name!r} {self.host}:{self.port}>"


def discover(timeout=5):
    return [Chromecast(d["host"], d.get("name"), d.get("port", 8009), d.get("model", "Chromecast built-in"))
            for d in _devices()]


def connect_by_ip(host, port=8009):
    for d in _devices():
        if d["host"] == host:
            return Chromecast(host, d.get("name"), port, d.get("model", "Chromecast built-in"))
    return Chromecast(host, None, port)


def _segment_iface(tv_ip, state):
    """The laptop interface that shares a link-layer segment with the TV."""
    tv = ipaddress.ip_address(tv_ip)
    for ifname, iface in netsim.addresses(state):
        if tv in iface.network and not iface.network.prefixlen == 32:
            return ifname
    return None


def _receiver_fetch(tv_ip, url):
    parts = urlsplit(url)
    try:
        host = parts.hostname
        port = parts.port or 80
        ipaddress.ip_address(host)
    except (ValueError, TypeError):
        return False
    state = netsim.load_state()
    iface = _segment_iface(tv_ip, state)
    if iface is None:
        return False
    local = {str(a.ip) for name, a in netsim.addresses(state) if name == iface}
    if host not in local:
        # The TV sends the SYN to its own router; that address does not exist
        # on the home network, so the connection just times out.
        return False
    verdict, _ = ufwsim.evaluate(tv_ip, host, "tcp", port, iface)
    if verdict != "ACCEPT":
        level = ufwsim.read_kv(ufwsim._path("/etc/ufw/ufw.conf")).get("LOGLEVEL", "low")
        if level != "off":
            try:
                with open(UFW_LOG, "a") as f:
                    f.write(f"{time.strftime('%b %d %H:%M:%S')} omarchy kernel: [UFW BLOCK] IN={iface} OUT= "
                            f"SRC={tv_ip} DST={host} LEN=60 TOS=0x00 PREC=0x00 TTL=64 ID={random.randint(1, 65535)} DF "
                            f"PROTO=TCP SPT={random.randint(32768, 60999)} DPT={port} WINDOW=65535 RES=0x00 SYN URGP=0\n")
            except OSError:
                pass
        return False
    return True
