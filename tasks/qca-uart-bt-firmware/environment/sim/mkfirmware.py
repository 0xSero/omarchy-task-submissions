"""Write the synthetic linux-firmware-atheros Bluetooth files and the package database.

The bytes are stand-ins (seeded filler), but each file has the header a Qualcomm TLV
file has, with its real build and ROM strings, so the usual inspection works.
Usage: mkfirmware.py [ROOT]   (default /)
"""
import hashlib
import json
import os
import random
import sys

ROOT = sys.argv[1] if len(sys.argv) > 1 else "/"
QCA = "/usr/lib/firmware/qca"
SIM = "/usr/lib/bt-sim"

# name: (build, platform, rom, size); the patch body is seeded by the build, so
# copies, renames and compressed copies keep it while an edited header doesn't
PATCHES = {
    "wcnhpbtfw21.tlv": ("BTFW.HSP.2.1.0-00660-USB_UART_PATCHZ-6", "QCA6490", "0201", 152784),
    "hpbtfw21.tlv": ("BTFW.HSP.2.1.0-00680-VER_PATCHZ-1", "QCA6490", "0201", 163332),
    "hmtbtfw20.tlv": ("BTFW.HMT.2.0.0-01390-PATCHZ-1", "WCN7850", "0200", 171204),
    "htbtfw20.tlv": ("BTFW.HST.2.0.0-02100-PATCHZ-3", "QCA6390", "0200", 120944),
}
NVMS = {
    "wcnhpnv21g.b111": ("BTFW.HSP.2.1.0-00660-USB_UART_PATCHZ-6", 6458),
    "wcnhpnv21g.b10c": ("BTFW.HSP.2.1.0-00660-USB_UART_PATCHZ-6", 6458),
    "wcnhpnv21g.bin": ("BTFW.HSP.2.1.0-00660-USB_UART_PATCHZ-6", 6450),
    "hpnv21g.b111": ("BTFW.HSP.2.1.0-00680-VER_PATCHZ-1", 6458),
    "hpnv21g.b10c": ("BTFW.HSP.2.1.0-00680-VER_PATCHZ-1", 6458),
    "hmtnv20.bin": ("BTFW.HMT.2.0.0-01390-PATCHZ-1", 7256),
}


def header(kind, size, strings):
    head = bytearray(256)
    head[0] = kind
    head[1:4] = (size - 4).to_bytes(3, "little")
    at = 16
    for s in strings:
        b = s.encode() + b"\0"
        head[at:at + len(b)] = b
        at += len(b) + 7
    return bytes(head)


def patch(build, platform, rom, size):
    body = random.Random(build).randbytes(size - 256)
    return header(0x01, size, [f"Patch Release PF={platform}ROM= {rom} BUILD={build}", build]) + body


def nvm(build, size):
    return header(0x02, size, [build]) + random.Random("nvm" + build + str(size)).randbytes(size - 256)


def main():
    files = {}
    for name, spec in PATCHES.items():
        files[f"{QCA}/{name}"] = patch(*spec)
    for name, spec in NVMS.items():
        files[f"{QCA}/{name}"] = nvm(*spec)
    digests = {}
    for path, data in files.items():
        for base in ("", SIM + "/pristine"):
            out = os.path.join(ROOT, (base + path).lstrip("/"))
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, "wb") as f:
                f.write(data)
        digests[path] = hashlib.sha256(data).hexdigest()
    packages = {
        "linux-firmware-atheros": {"version": "20261124-1", "repo": "core",
                                   "desc": "Firmware files for Linux - Atheros / Qualcomm wireless and Bluetooth",
                                   "files": digests},
        "bluez": {"version": "5.88-1", "repo": "extra", "desc": "Daemons for the bluetooth protocol stack", "files": {}},
        "pods": {"version": "1.0.8-1", "repo": "omarchy", "desc": "AirPods daemon and bar plugin for Omarchy", "files": {}},
        "linux-omarchy": {"version": "7.3.6-47", "repo": "omarchy", "desc": "The Omarchy kernel", "files": {}},
    }
    out = os.path.join(ROOT, SIM.lstrip("/"), "packages.json")
    with open(out, "w") as f:
        json.dump(packages, f, indent=1)


if __name__ == "__main__":
    main()
