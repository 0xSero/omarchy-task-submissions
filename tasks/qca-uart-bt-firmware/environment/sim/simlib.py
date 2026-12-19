"""Simulated Bluetooth stack of an ASUS Zenbook 14 UX3480QA (Qualcomm WCN6855 on UART).

The container has no radio. This module stands in for the kernel's firmware loader,
the controller, BlueZ and PipeWire, so the usual tools behave like the real laptop's.
"""
import hashlib
import json
import lzma
import os
import glob
import re
import shlex
import time

KVER = "7.3.6-47-omarchy"
FW = "/usr/lib/firmware"
SIM = "/usr/lib/bt-sim"
STATE = "/var/lib/bt-sim/state.json"
SYSLOG = "/var/log/bt-sim/system.journal"
USERLOG = "/var/log/bt-sim/user.journal"
BTMON = "/var/log/bt-sim/last-capture.txt"
HOME = "/home/demo"
HOST = "zenbook"
MAC = "F4:34:F0:5A:1C:72"
CARD = "bluez_card." + MAC.replace(":", "_")
SINK = "bluez_output." + MAC.replace(":", "_") + ".1"
SOURCE = "bluez_input." + MAC
PATCH = "qca/wcnhpbtfw21.tlv"
NVM = "qca/wcnhpnv21g.b111"
CHIP_ROM = "0201"
# Patch bodies (bytes after the 256-byte header) that stream reliably on this board.
GOOD_BODIES = {"2af661d74ca74c25"}
MIC_HOLD_SEC = 60

UNIT_DIR = "/etc/systemd/system"
UNIT_DIRS = [UNIT_DIR, "/usr/local/lib/systemd/system"]
MAINCONF = "/etc/bluetooth/main.conf"
WP_DIRS = [HOME + "/.config/wireplumber/wireplumber.conf.d", "/etc/wireplumber/wireplumber.conf.d"]
PODS_SETTINGS = HOME + "/.local/state/pods/settings.json"

# HCI packet type bits. BR bits mean "may be used"; EDR bits mean "shall not be used".
DM3, DH3, DM5, DH5 = 0x0400, 0x0800, 0x4000, 0x8000
EDR2 = 0x0002 | 0x0100 | 0x1000
EDR3 = 0x0004 | 0x0200 | 0x2000
ALL_TYPES = 0xCC18

PHYS = ["BR1M1SLOT", "BR1M3SLOT", "BR1M5SLOT", "EDR2M1SLOT", "EDR2M3SLOT", "EDR2M5SLOT",
        "EDR3M1SLOT", "EDR3M3SLOT", "EDR3M5SLOT", "LE1MTX", "LE1MRX", "LE2MTX", "LE2MRX",
        "LECODEDTX", "LECODEDRX"]


# ---------------------------------------------------------------- files and logs

def now():
    return time.strftime("%b %d %H:%M:%S")


def log(path, ident, msg):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a") as f:
        f.write(f"{now()} {HOST} {ident}: {msg}\n")


def kmsg(msg):
    log(SYSLOG, "kernel", msg)


def load_state():
    try:
        with open(STATE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return boot()


def save_state(state):
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE, "w") as f:
        json.dump(state, f, indent=1)


def sha256(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def package_manifest():
    with open(SIM + "/packages.json") as f:
        return json.load(f)


# ---------------------------------------------------------------- firmware loader

def search_dirs():
    return [f"{FW}/updates/{KVER}", f"{FW}/updates", f"{FW}/{KVER}", FW]


def request_firmware(name):
    """Return (path, bytes, error) the way the kernel's firmware loader would find it."""
    for suffix in ("", ".zst", ".xz"):
        for d in search_dirs():
            path = os.path.join(d, name + suffix)
            if not os.path.isfile(path):
                continue
            with open(path, "rb") as f:
                data = f.read()
            if suffix == ".xz":
                try:
                    data = lzma.decompress(data)
                except lzma.LZMAError:
                    return path, None, f"failed to decompress {name}{suffix}"
            elif suffix == ".zst":
                if not data.startswith(b"\x28\xb5\x2f\xfd"):
                    return path, None, f"failed to decompress {name}{suffix}"
                return path, None, f"failed to decompress {name}{suffix} (zstd frame not supported here)"
            return path, data, None
    return None, None, "error -2"


def parse_patch(data):
    """Read a Qualcomm TLV rampatch: build string, family, build number and ROM."""
    if not data or data[0] != 0x01 or len(data) < 64:
        return None
    text = data.decode("latin-1")
    build = re.search(r"BUILD=(BTFW\.([A-Z]+)\.([0-9.]+)-(\d+)-[A-Z_]+-\d+)", text)
    rom = re.search(r"ROM= ?([0-9A-Fa-f]{4})", text)
    if not build or not rom:
        return None
    body = hashlib.sha256(data[256:]).hexdigest()[:16]
    return {"build": build[1], "family": build[2], "number": int(build[4]), "rom": rom[1],
            "reliable": body in GOOD_BODIES}


def parse_nvm(data):
    return bool(data) and data[0] == 0x02 and len(data) > 256


# ---------------------------------------------------------------- configuration the stack reads

def main_conf():
    """ControllerMode and Experimental from the [General] section of BlueZ's main.conf."""
    conf = {"ControllerMode": "dual", "Experimental": False}
    try:
        lines = open(MAINCONF, errors="replace").read().splitlines()
    except OSError:
        return conf
    section = None
    for line in lines:
        line = line.strip()
        if line.startswith("["):
            section = line.strip("[]").strip()
        elif section == "General" and "=" in line and not line.startswith("#"):
            key, value = (x.strip() for x in line.split("=", 1))
            if key == "ControllerMode":
                conf[key] = value.lower()
            elif key == "Experimental":
                conf[key] = value.lower() in ("true", "yes", "on", "1")
    return conf


PTYPE_NAMES = {"DM1": 0x0008, "DH1": 0x0010, "DM3": DM3, "DH3": DH3, "DM5": DM5, "DH5": DH5,
               "2-DH1": 0x0002, "3-DH1": 0x0004, "2-DH3": 0x0100, "3-DH3": 0x0200,
               "2-DH5": 0x1000, "3-DH5": 0x2000}


def parse_ptype(arg):
    """hcitool cpt packet types: a hex mask, or names such as DM1,DH1,2-DH5."""
    if re.fullmatch(r"0x[0-9a-fA-F]+", arg):
        return int(arg, 16)
    mask = EDR2 | EDR3
    for name in arg.upper().split(","):
        bit = PTYPE_NAMES.get(name.strip())
        if bit is None:
            continue
        mask = mask & ~bit if bit & (EDR2 | EDR3) else mask | bit
    return mask


def enabled_units():
    """Unit files enabled through a .wants directory."""
    units = {}
    for base in UNIT_DIRS:
        for wants in sorted(glob.glob(base + "/*.wants")):
            for name in sorted(os.listdir(wants)):
                path = os.path.join(wants, name)
                if os.path.isfile(path):
                    units.setdefault(name, os.path.realpath(path))
    return list(units.values())


def unit_commands(unit):
    """Commands a unit runs when it starts, plus the lines of any script it runs."""
    try:
        text = open(unit, errors="replace").read()
    except OSError:
        return []
    cmds = []
    for m in re.finditer(r"^Exec(?:StartPre|Start|StartPost)\s*=\s*[-@:+!]*(.*)$", text, re.M):
        cmds.append(m[1].strip())
        try:
            words = shlex.split(m[1], comments=True)
        except ValueError:
            continue
        for word in words[:4]:
            if word.startswith("/") and os.path.isfile(word):
                with open(word, "rb") as f:
                    head = f.read(200000)
                if b"\0" not in head:
                    cmds += [l.strip() for l in head.decode(errors="replace").splitlines()
                             if l.strip() and not l.strip().startswith("#")]
    return cmds


def unit_tweaks(units):
    """What units change when they run: the PHY selection (btmgmt phy) and packet types (hcitool cpt)."""
    phys, ptype = None, None
    for cmd in (c for u in units for c in unit_commands(u)):
        for part in re.split(r"&&|;|\|\|", cmd):
            try:
                words = shlex.split(part, comments=True)
            except ValueError:
                continue
            names = [os.path.basename(w) for w in words]
            if "btmgmt" in names:
                rest = [w for w in words[names.index("btmgmt") + 1:]]
                if "phy" in rest:
                    want = [w.upper() for w in rest[rest.index("phy") + 1:] if w.upper() in PHYS]
                    if want:
                        phys = [p for p in PHYS if p in want or p in ("BR1M1SLOT", "LE1MTX", "LE1MRX")]
            if "hcitool" in names:
                rest = words[names.index("hcitool") + 1:]
                if "cpt" in rest and len(rest) >= rest.index("cpt") + 3:
                    ptype = parse_ptype(rest[rest.index("cpt") + 2])
    return phys, ptype


def hfp_enabled():
    """False when a WirePlumber rule removes the hands-free roles or backend."""
    for d in WP_DIRS:
        if not os.path.isdir(d):
            continue
        for name in sorted(os.listdir(d)):
            path = os.path.join(d, name)
            if not name.endswith(".conf") or not os.path.isfile(path):
                continue
            text = re.sub(r"#.*", "", open(path, errors="replace").read())
            roles = re.search(r"bluez5\.roles\s*=\s*\[([^\]]*)\]", text)
            if roles and not re.search(r"\b(hfp_hf|hsp_hs)\b", roles[1]):
                return False
            if re.search(r"bluez5\.hfphsp-backend\s*=\s*\"?none", text):
                return False
    return True


def pods_microphone():
    try:
        with open(PODS_SETTINGS) as f:
            return json.load(f).get("microphone", "auto")
    except (OSError, ValueError):
        return "auto"


def ptype_from_phys(selected):
    mask = ALL_TYPES
    if "BR1M3SLOT" not in selected:
        mask &= ~(DM3 | DH3)
    if "BR1M5SLOT" not in selected:
        mask &= ~(DM5 | DH5)
    if not any(p.startswith("EDR2M") for p in selected):
        mask |= EDR2
    if not any(p.startswith("EDR3M") for p in selected):
        mask |= EDR3
    return mask


def describe(mask):
    allowed = [n for n, bit in (("DM1", 0x0008), ("DH1", 0x0010), ("DM3", DM3), ("DH3", DH3),
                                 ("DM5", DM5), ("DH5", DH5)) if mask & bit]
    allowed += [n for n, bit in (("2-DH1", 0x0002), ("3-DH1", 0x0004), ("2-DH3", 0x0100),
                                  ("3-DH3", 0x0200), ("2-DH5", 0x1000), ("3-DH5", 0x2000))
                if not mask & bit]
    return allowed


# ---------------------------------------------------------------- boot and links

def boot():
    """Power on the simulated machine: load firmware, start bluetoothd, let the AirPods connect."""
    for path in (SYSLOG, USERLOG, BTMON):
        if os.path.exists(path):
            os.remove(path)
    old = {}
    try:
        old = json.load(open(STATE))
    except (OSError, ValueError):
        pass
    # Pairing and rfkill state survive a reboot; everything else starts fresh.
    state = {"controller": None, "phys": list(PHYS), "conn": None, "profile": "a2dp-sink", "mic_live": 0,
             "bredr": True, "paired": old.get("paired", True), "rfkill_bt": old.get("rfkill_bt", False),
             "rfkill_wifi": old.get("rfkill_wifi", False)}
    kmsg("Bluetooth: Core ver 2.22")
    kmsg("Bluetooth: HCI UART protocol QCA registered")
    kmsg("Bluetooth: hci0: setting up wcn6855")
    kmsg("Bluetooth: hci0: QCA Product ID   :0x00000013")
    kmsg("Bluetooth: hci0: QCA SOC Version  :0x400c1211")
    kmsg("Bluetooth: hci0: QCA ROM Version  :0x00000201")
    kmsg("Bluetooth: hci0: QCA Patch Version:0x000038e6")
    kmsg("Bluetooth: hci0: QCA controller version 0x12110201")
    kmsg(f"Bluetooth: hci0: QCA Downloading {PATCH}")
    path, data, err = request_firmware(PATCH)
    if path is None:
        kmsg(f"bluetooth hci0: Direct firmware load for {PATCH} failed with error -2")
        kmsg(f"Bluetooth: hci0: QCA Failed to request file: {PATCH} (-2)")
        kmsg("Bluetooth: hci0: QCA Failed to download patch (-2)")
        return finish_boot(state)
    info = parse_patch(data) if data is not None else None
    if err or info is None:
        kmsg(f"Bluetooth: hci0: QCA {err or 'Invalid TLV patch file'}")
        kmsg("Bluetooth: hci0: QCA Failed to download patch (-22)")
        return finish_boot(state)
    if info["rom"] != CHIP_ROM:
        kmsg("Bluetooth: hci0: QCA Failed to send TLV segment (-110)")
        kmsg("Bluetooth: hci0: QCA Failed to download patch (-110)")
        kmsg("Bluetooth: hci0: Retry BT power ON:1")
        kmsg("Bluetooth: hci0: QCA Failed to send TLV segment (-110)")
        kmsg("Bluetooth: hci0: setup failed (-110)")
        return finish_boot(state)
    kmsg(f"Bluetooth: hci0: QCA Downloading {NVM}")
    _, nvm, nerr = request_firmware(NVM)
    if nvm is None or not parse_nvm(nvm):
        kmsg(f"Bluetooth: hci0: QCA Failed to request file: {NVM} ({nerr or -22})")
        kmsg("Bluetooth: hci0: QCA Failed to download NVM (-2)")
        return finish_boot(state)
    kmsg(f"Bluetooth: hci0: QCA FW build version: {info['build']}")
    kmsg("Bluetooth: hci0: QCA setup on UART is completed")
    kmsg("Bluetooth: MGMT ver 1.23")
    state["controller"] = info
    return finish_boot(state)


def finish_boot(state):
    if state["controller"] is None:
        log(SYSLOG, "bluetoothd[598]", "Bluetooth daemon 5.88")
        log(SYSLOG, "bluetoothd[598]", "No default controller available")
        save_state(state)
        return state
    start_bluetoothd(state)
    save_state(state)
    return state


def start_bluetoothd(state):
    log(SYSLOG, "bluetoothd[598]", "Bluetooth daemon 5.88")
    log(SYSLOG, "bluetoothd[598]", "Starting SDP server")
    conf = main_conf()
    state["bredr"] = conf["ControllerMode"] != "le"
    if conf["Experimental"]:
        log(SYSLOG, "bluetoothd[598]", "Bluetooth management interface 1.23 initialized")
        log(SYSLOG, "bluetoothd[598]", "Advertisement monitor manager registered (experimental)")
    if conf["ControllerMode"] not in ("dual", "bredr", "le"):
        log(SYSLOG, "bluetoothd[598]", f"Invalid ControllerMode value '{conf['ControllerMode']}'")
        state["bredr"] = True
    phys, ptype = unit_tweaks(enabled_units())
    if phys is not None:
        state["phys"] = phys
        log(SYSLOG, "btmgmt[611]", "PHY configuration successfully set")
    if not state["bredr"]:
        log(SYSLOG, "bluetoothd[598]", "BR/EDR is disabled (ControllerMode = le); classic devices cannot connect")
        return
    # The AirPods are in the user's ears and connect on their own: an incoming link.
    connect(state, incoming=True)
    if ptype is not None and state["conn"]:
        change_ptype(state, ptype)


def change_ptype(state, mask):
    state["conn"]["ptype"] = mask
    log(SYSLOG, "kernel", f"Bluetooth: hci0: connection {state['conn']['handle']:#06x} packet type {mask:#06x}")


def connect(state, incoming):
    if (state["controller"] is None or not state.get("bredr", True) or not state.get("paired", True)
            or state.get("rfkill_bt")):
        return False
    # The kernel applies the PHY selection only to links it opens itself.
    mask = ALL_TYPES if incoming else ptype_from_phys(state["phys"])
    handle = 0x0011 if state["conn"] is None else state["conn"]["handle"] + 2
    state["conn"] = {"handle": handle, "ptype": mask, "incoming": incoming}
    state["profile"] = "a2dp-sink"
    log(SYSLOG, "bluetoothd[598]", f"Connected {MAC} ({'incoming' if incoming else 'outgoing'})")
    return True


def disconnect(state, reason="Remote User Terminated Connection (0x13)"):
    if state["conn"]:
        log(SYSLOG, "bluetoothd[598]", f"Disconnected {MAC}: {reason}")
    state["conn"] = None


# ---------------------------------------------------------------- the controller model

def link_rates(state):
    mask = state["conn"]["ptype"]
    return {"edr3": not mask & EDR3, "edr2": not mask & EDR2,
            "multislot": bool(mask & (DM3 | DH3 | DM5 | DH5))}


def a2dp_outcome(state):
    """'ok', 'choppy' or 'stall' for an AAC stream on the current link."""
    r = link_rates(state)
    fixed = state["controller"]["reliable"]
    if not r["multislot"] and not (r["edr2"] or r["edr3"]):
        return "choppy"
    if fixed:
        return "ok"
    if r["edr3"]:
        return "stall"
    if r["edr2"]:
        return "choppy"
    return "ok"


def hfp_outcome(state):
    r = link_rates(state)
    if not state["controller"]["reliable"] and r["edr3"]:
        return "stall"
    if time.time() - state.get("mic_live", 0) < MIC_HOLD_SEC:
        return "silent"
    return "ok"


def capture(lines):
    os.makedirs(os.path.dirname(BTMON), exist_ok=True)
    with open(BTMON, "w") as f:
        f.write("\n".join(lines) + "\n")


def capture_header(state):
    c = state["conn"]
    mask = c["ptype"]
    t0 = time.time()
    stamp = lambda dt: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t0 + dt)) + f".{int((dt % 1) * 1e6):06d}"
    lines = ["Bluetooth monitor ver 5.88", f"= Note: Linux version {KVER} (aarch64)"]
    if c["incoming"]:
        lines += [f"> HCI Event: Connect Request (0x04) plen 10  [hci0] {stamp(0)}",
                  f"        Address: {MAC} (Apple, Inc.)", "        Link type: ACL (0x01)",
                  f"< HCI Command: Accept Connection Request (0x01|0x0009) plen 7  [hci0] {stamp(0.001)}"]
    else:
        lines += [f"< HCI Command: Create Connection (0x01|0x0005) plen 13  [hci0] {stamp(0)}",
                  f"        Address: {MAC} (Apple, Inc.)", f"        Packet type: {ptype_from_phys(state['phys']):#06x}"]
    lines += [f"> HCI Event: Connect Complete (0x03) plen 11  [hci0] {stamp(0.21)}",
              "        Status: Success (0x00)", f"        Handle: {c['handle']}", f"        Address: {MAC} (Apple, Inc.)",
              f"> HCI Event: Read Remote Supported Features (0x0b) plen 11  [hci0] {stamp(0.23)}",
              "        Features: 0xbf 0xfe 0xcf 0xfe 0xdb 0xff 0x7b 0x87",
              "          3 slot packets", "          5 slot packets",
              "          Enhanced Data Rate ACL 2 Mbps mode", "          Enhanced Data Rate ACL 3 Mbps mode",
              "          3-slot Enhanced Data Rate ACL packets", "          5-slot Enhanced Data Rate ACL packets"]
    if c["ptype"] != ALL_TYPES or not c["incoming"]:
        lines += [f"> HCI Event: Connection Packet Type Changed (0x1d) plen 5  [hci0] {stamp(0.3)}",
                  "        Status: Success (0x00)", f"        Handle: {c['handle']}", f"        Packet type: {mask:#06x}"]
        lines += [f"          {n} may be used" for n in describe(mask)]
    lines += [f"> HCI Event: Max Slots Change (0x1b) plen 3  [hci0] {stamp(0.31)}",
              f"        Handle: {c['handle']}", f"        Max slots: {5 if link_rates(state)['multislot'] or link_rates(state)['edr2'] else 1}"]
    return lines, stamp


def a2dp_capture(state, outcome):
    lines, stamp = capture_header(state)
    h = state["conn"]["handle"]
    t = 1.0
    lines += [f"< ACL: Handle {h} flags 0x00 dlen 12  [hci0] {stamp(t)}",
              "      Channel: 64 len 8 [PSM 25 mode Basic (0x00)] {chan 0}", "      AVDTP: Start (0x07) Command (0x00) type 0x00 label 3 nosp 0",
              f"> HCI Event: Number of Completed Packets (0x13) plen 5  [hci0] {stamp(t + 0.004)}",
              f"        Handle: {h}", "        Count: 1"]
    t += 0.05
    if outcome == "stall":
        for i in range(7):
            lines += [f"< ACL: Handle {h} flags 0x00 dlen {423 + i % 3}  [hci0] {stamp(t)}",
                      "      Channel: 65 len 419 [PSM 25 mode Basic (0x00)] {chan 1}"]
            t += 0.021
        lines += [f"< ACL: Handle {h} flags 0x00 dlen 14  [hci0] {stamp(t + 1.5)}",
                  "      Channel: 64 len 10 [PSM 25 mode Basic (0x00)] {chan 0}",
                  f"> HCI Event: Disconnect Complete (0x05) plen 4  [hci0] {stamp(t + 8.2)}",
                  "        Status: Success (0x00)", f"        Handle: {h}", "        Reason: Connection Timeout (0x08)"]
    else:
        gaps = {"ok": [], "choppy": [6, 13, 19, 27, 31, 38]}[outcome]
        step = 0.0213 if outcome == "ok" else 0.05
        for i in range(45):
            lines += [f"< ACL: Handle {h} flags 0x00 dlen {423 + i % 7}  [hci0] {stamp(t)}",
                      "      Channel: 65 len 419 [PSM 25 mode Basic (0x00)] {chan 1}"]
            done = t + (0.006 if outcome == "ok" else 0.04)
            if i in gaps:
                done += 0.12 + (i % 3) * 0.05
            lines += [f"> HCI Event: Number of Completed Packets (0x13) plen 5  [hci0] {stamp(done)}",
                      f"        Handle: {h}", "        Count: 1"]
            t = max(t + step, done if i in gaps else t + step)
    capture(lines)


def hfp_capture(state, outcome):
    lines, stamp = capture_header(state)
    h = state["conn"]["handle"]
    lines += [f"> ACL: Handle {h} flags 0x02 dlen 17  [hci0] {stamp(1.0)}",
              "      Channel: 65 len 13 [PSM 3 mode Basic (0x00)] {chan 2}", "      RFCOMM: AT+BRSF=959",
              f"< ACL: Handle {h} flags 0x00 dlen 26  [hci0] {stamp(1.01)}", "      RFCOMM: +BRSF: 3943 / OK",
              f"> ACL: Handle {h} flags 0x02 dlen 18  [hci0] {stamp(1.05)}", "      RFCOMM: AT+CIND=?",
              f"< ACL: Handle {h} flags 0x00 dlen 140  [hci0] {stamp(1.06)}", "      RFCOMM: +CIND: (\"service\",(0,1)),(\"call\",(0,1)),..."]
    if outcome == "stall":
        lines += [f"> HCI Event: Disconnect Complete (0x05) plen 4  [hci0] {stamp(21.1)}",
                  "        Status: Success (0x00)", f"        Handle: {h}", "        Reason: Remote User Terminated Connection (0x13)"]
    else:
        lines += [f"> HCI Event: Number of Completed Packets (0x13) plen 5  [hci0] {stamp(1.07)}",
                  f"        Handle: {h}", "        Count: 1",
                  f"< HCI Command: Enhanced Setup Synchronous Connection (0x01|0x003d) plen 59  [hci0] {stamp(1.2)}",
                  f"> HCI Event: Synchronous Connect Complete (0x2c) plen 17  [hci0] {stamp(1.6)}",
                  "        Status: Success (0x00)", "        Link type: eSCO (0x02)", "        Air mode: Transparent (0x03)"]
        lines += [f"> BR-ESCO: Handle {h + 1} flags 0x00 dlen 60  [hci0] {stamp(1.61 + i * 0.0075)}" for i in range(8)]
    capture(lines)


def play(state):
    """Stream AAC to the AirPods. Returns the outcome and logs what PipeWire would."""
    if state["conn"] is None or state["profile"] != "a2dp-sink":
        log(USERLOG, "wireplumber[1288]", "stream moved to alsa_output.platform-sound.HiFi__Speaker__sink")
        return "speakers"
    outcome = a2dp_outcome(state)
    a2dp_capture(state, outcome)
    if outcome == "stall":
        log(USERLOG, "wireplumber[1288]", f"spa.bluez5: Failure in Bluetooth audio transport /org/bluez/hci0/dev_{MAC.replace(':', '_')}/fd3")
        log(USERLOG, "pipewire[1290]", f"pw.node: ({SINK}-105) running -> error (Received error event)")
        log(USERLOG, "wireplumber[1288]", "stream moved to alsa_output.platform-sound.HiFi__Speaker__sink")
        disconnect(state, "Connection Timeout (0x08)")
        connect(state, incoming=True)  # still in the user's ears: they come back on their own
    elif outcome == "choppy":
        for n in (412, 977, 1530, 2201):
            log(USERLOG, "pipewire[1290]", f"spa.bluez5.sink.media: Missing completion reports for packet {n} (sent 31 ms ago). Bluetooth adapter firmware bug?")
    save_state(state)
    return outcome


def set_profile(state, profile):
    if state["conn"] is None:
        return "Failure: No such entity"
    if profile.startswith("headset-head-unit"):
        if not hfp_enabled():
            return "Failure: No such entity"
        outcome = hfp_outcome(state)
        hfp_capture(state, outcome)
        if outcome == "stall":
            log(USERLOG, "wireplumber[1288]", "spa.bluez5.native: RFCOMM receive timeout, hands-free setup failed")
            disconnect(state)
            connect(state, incoming=True)
            save_state(state)
            return None
    state["profile"] = profile
    save_state(state)
    return None


def record_hfp(state):
    """Return 'ok', 'silent' or 'failed' for recording from the hands-free microphone."""
    if state["conn"] is None or not state["profile"].startswith("headset-head-unit"):
        return "failed"
    return hfp_outcome(state)
