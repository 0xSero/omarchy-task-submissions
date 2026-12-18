"""Build Windows registry exports and BlueZ state, and the expected result.

Used by the verifier to generate fresh cases. Classic (BR/EDR) link keys are
stored by Windows as values named after the device MAC under
ControlSet00N\\Services\\BTHPORT\\Parameters\\Keys\\<adapter MAC>, and BlueZ
keeps them as [LinkKey] Key= in /var/lib/bluetooth/<ADAPTER>/<DEVICE>/info.
"""

import random

UUIDS = ("0000110b-0000-1000-8000-00805f9b34fb;0000110e-0000-1000-8000-00805f9b34fb;"
         "0000111e-0000-1000-8000-00805f9b34fb;")


def mac(rng):
    return ":".join(f"{rng.randrange(256):02X}" for _ in range(6))


def key(rng):
    return "".join(f"{rng.randrange(256):02X}" for _ in range(16))


def reg_mac(m):
    return m.replace(":", "").lower()


def reg_hex(k):
    return "hex:" + ",".join(k[i:i + 2].lower() for i in range(0, len(k), 2))


def info_classic(name, link_key, dual_mode, rng):
    lines = ["[General]", f"Name={name}", "Class=0x240404",
             "SupportedTechnologies=BR/EDR;LE;" if dual_mode else "SupportedTechnologies=BR/EDR;",
             "Trusted=true", "Blocked=false", "WakeAllowed=true", f"Services={UUIDS}", ""]
    if dual_mode:
        lines += ["[IdentityResolvingKey]", f"Key={key(rng)}", ""]
    lines += ["[LinkKey]", f"Key={link_key}", "Type=4", "PINLength=0", ""]
    if dual_mode:
        lines += ["[LongTermKey]", f"Key={key(rng)}", "Authenticated=2", "EncSize=16",
                  f"EDiv={rng.randrange(65536)}", f"Rand={rng.randrange(2**63)}", ""]
    lines += ["[DeviceID]", "Source=1", f"Vendor={rng.randrange(4096)}",
              f"Product={rng.randrange(65536)}", "Version=1", ""]
    return "\n".join(lines)


def info_le(name, rng):
    return "\n".join(["[General]", f"Name={name}", "Appearance=0x03c2", "AddressType=static",
                      "SupportedTechnologies=LE;", "Trusted=true", "Blocked=false", "",
                      "[IdentityResolvingKey]", f"Key={key(rng)}", "",
                      "[LongTermKey]", f"Key={key(rng)}", "Authenticated=0", "EncSize=16",
                      f"EDiv={rng.randrange(65536)}", f"Rand={rng.randrange(2**63)}", "",
                      "[ConnectionParameters]", "MinInterval=6", "MaxInterval=9",
                      "Latency=44", "Timeout=216", ""])


def le_subkey(rng):
    rand = rng.randrange(2**64).to_bytes(8, "little")
    return [
        f'"LTK"={reg_hex(key(rng))}',
        '"KeyLength"=dword:00000010',
        '"ERand"=hex(b):' + ",".join(f"{b:02x}" for b in rand),
        f'"EDIV"=dword:{rng.randrange(65536):08x}',
        f'"IRK"={reg_hex(key(rng))}',
        '"Address"=hex(b):' + ",".join(f"{rng.randrange(256):02x}" for _ in range(8)),
        '"AddressType"=dword:00000001',
        '"AuthReq"=dword:0000002d',
    ]


class Case:
    """One machine: BlueZ files, a registry export and the expected keys."""

    def __init__(self, rng, devices=None, adapter=None, other_adapter=None, current=None):
        self.adapter = adapter or mac(rng)
        self.other_adapter = other_adapter or mac(rng)
        self.current = current or rng.choice((1, 2))
        self.stale = 3 - self.current
        self.bluez = {}      # device MAC -> info text
        self.expected = {}   # device MAC -> expected [LinkKey] Key, or None if untouched
        self.windows = {}    # control set -> adapter MAC -> device MAC -> key
        self.le_windows = {} # adapter MAC -> device MAC -> LE value lines
        for cs in (1, 2):
            self.windows[cs] = {self.adapter: {}, self.other_adapter: {}}
        self.le_windows = {self.adapter: {}}
        for d in devices or self.random_devices(rng):
            self.add(rng, **d)

    def random_devices(self, rng):
        kinds = ["both", "both", "same", "windows-only", "linux-only", "le", "other-adapter"]
        rng.shuffle(kinds)
        kinds = kinds[:rng.randrange(2, len(kinds) + 1)]
        if "both" not in kinds:
            kinds.append("both")
        return [{"kind": k, "name": f"Device {i}", "dual_mode": rng.random() < 0.5}
                for i, k in enumerate(kinds)]

    def add(self, rng, kind, name, dual_mode=False, device=None, linux_key=None, windows_key=None):
        device = device or mac(rng)
        linux_key = linux_key or key(rng)
        windows_key = windows_key or key(rng)
        current, stale = self.windows[self.current], self.windows[self.stale]
        if kind == "both":
            self.bluez[device] = info_classic(name, linux_key, dual_mode, rng)
            current[self.adapter][device] = windows_key
            stale[self.adapter][device] = key(rng)
            current[self.other_adapter][device] = key(rng)
            self.expected[device] = windows_key
        elif kind == "same":
            self.bluez[device] = info_classic(name, linux_key, dual_mode, rng)
            current[self.adapter][device] = linux_key
            stale[self.adapter][device] = key(rng)
            self.expected[device] = linux_key
        elif kind == "windows-only":
            current[self.adapter][device] = windows_key
        elif kind == "linux-only":
            self.bluez[device] = info_classic(name, linux_key, dual_mode, rng)
            stale[self.adapter][device] = key(rng)
            self.expected[device] = linux_key
        elif kind == "other-adapter":
            self.bluez[device] = info_classic(name, linux_key, dual_mode, rng)
            current[self.other_adapter][device] = windows_key
            self.expected[device] = linux_key
        elif kind == "le":
            self.bluez[device] = info_le(name, rng)
            self.le_windows[self.adapter][device] = le_subkey(rng)
            self.expected[device] = None
        return device

    def export(self):
        root = "HKEY_LOCAL_MACHINE\\SYSTEM"
        out = ["Windows Registry Editor Version 5.00", "",
               f"[{root}\\Select]", f'"Current"=dword:{self.current:08x}',
               f'"Default"=dword:{self.current:08x}', '"Failed"=dword:00000000',
               f'"LastKnownGood"=dword:{self.stale:08x}', ""]
        for cs in (1, 2):
            base = f"{root}\\ControlSet{cs:03d}\\Services\\BTHPORT"
            out += [f"[{base}]", '"Type"=dword:00000001', '"Start"=dword:00000003', "",
                    f"[{base}\\Parameters]", '"SystemRemoteWakeSupported"=dword:00000001', "",
                    f"[{base}\\Parameters\\Keys]", ""]
            for adapter in sorted(self.windows[cs]):
                out.append(f"[{base}\\Parameters\\Keys\\{reg_mac(adapter)}]")
                out.append(f'"CentralIRK"={reg_hex("0" * 32)}')
                for device in sorted(self.windows[cs][adapter]):
                    out.append(f'"{reg_mac(device)}"={reg_hex(self.windows[cs][adapter][device])}')
                out.append("")
                if cs == self.current:
                    for device, values in sorted(self.le_windows.get(adapter, {}).items()):
                        out.append(f"[{base}\\Parameters\\Keys\\{reg_mac(adapter)}\\{reg_mac(device)}]")
                        out += values + [""]
        return "\r\n".join(out) + "\r\n"
