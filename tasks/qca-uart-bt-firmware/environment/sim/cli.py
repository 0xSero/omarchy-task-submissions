#!/usr/bin/env python3
"""Stand-ins for the tools of the simulated laptop, chosen by the name they're run as."""
import json
import os
import random
import shutil
import struct
import sys
import wave

sys.path.insert(0, "/usr/lib/bt-sim")
import simlib as s  # noqa: E402

TOOL = sys.argv[1] if len(sys.argv) > 1 else ""
ARGS = sys.argv[2:]


def die(msg, code=1):
    print(msg, file=sys.stderr)
    sys.exit(code)


def journalctl():
    path = s.USERLOG if "--user" in ARGS else s.SYSLOG
    lines = open(path).read().splitlines() if os.path.exists(path) else []
    if "-k" in ARGS or "--dmesg" in ARGS:
        lines = [l for l in lines if " kernel: " in l]
    for i, a in enumerate(ARGS):
        unit = ARGS[i + 1] if a in ("-u", "--unit") and i + 1 < len(ARGS) else a[7:] if a.startswith("--unit=") else None
        if unit:
            name = unit.removesuffix(".service")
            idents = {"bluetooth": ("bluetoothd", "btmgmt"), "pipewire": ("pipewire",), "wireplumber": ("wireplumber",)}.get(name, (name,))
            lines = [l for l in lines if any(f" {i}[" in l for i in idents)]
        if a == "-n" and i + 1 < len(ARGS):
            lines = lines[-int(ARGS[i + 1]):]
    cat = any(a in ("-o", "--output=cat") for a in ARGS) and "cat" in ARGS or "--output=cat" in ARGS
    for l in lines:
        print(l.split(": ", 1)[1] if cat else l)
    if not lines:
        print("-- No entries --")


def dmesg():
    for l in open(s.SYSLOG).read().splitlines() if os.path.exists(s.SYSLOG) else []:
        if " kernel: " in l:
            print(l.split(" kernel: ", 1)[1])


def btmgmt():
    st = s.load_state()
    if st["controller"] is None:
        die("Unable to open hci0: No such device")
    if not ARGS or ARGS[0] == "info":
        print("hci0:\tPrimary controller\n\taddr 10:2B:41:7E:22:90 version 12 manufacturer 29 class 0x7c010c")
        print("\tsupported settings: powered connectable fast-connectable discoverable bondable link-security ssp br/edr le secure-conn")
        print("\tcurrent settings: powered connectable bondable ssp br/edr le secure-conn\n\tname zenbook")
        return
    if ARGS[0] == "phy":
        if len(ARGS) == 1:
            print("Supported phys: " + " ".join(s.PHYS))
            print("Configurable phys: " + " ".join(p for p in s.PHYS if p not in ("BR1M1SLOT", "LE1MTX", "LE1MRX")))
            print("Selected phys: " + " ".join(st["phys"]))
            return
        want = ARGS[1:]
        bad = [p for p in want if p not in s.PHYS]
        if bad:
            die(f"Unsupported PHY {bad[0]}")
        st["phys"] = [p for p in s.PHYS if p in want or p in ("BR1M1SLOT", "LE1MTX", "LE1MRX")]
        s.save_state(st)
        print("PHY configuration successfully set")
        return
    die(f"btmgmt: '{ARGS[0]}' is not available in this sandbox (try info, phy)")


def bluetoothctl():
    st = s.load_state()
    if st["controller"] is None:
        print("No default controller available")
        return
    cmd = ARGS[0] if ARGS else "show"
    if cmd in ("info", "devices") and not st.get("paired", True):
        if cmd == "info":
            die(f"Device {s.MAC} not available")
        return
    if cmd in ("info", "devices"):
        if cmd == "devices":
            print(f"Device {s.MAC} AirPods Pro")
            return
        print(f"Device {s.MAC} (public)\n\tName: AirPods Pro\n\tAlias: AirPods Pro\n\tClass: 0x00240418\n\tIcon: audio-headset")
        print(f"\tPaired: yes\n\tBonded: yes\n\tTrusted: yes\n\tConnected: {'yes' if st['conn'] else 'no'}")
        print("\tUUID: Audio Sink                (0000110b-0000-1000-8000-00805f9b34fb)")
        print("\tUUID: Handsfree                 (0000111e-0000-1000-8000-00805f9b34fb)")
        return
    if cmd == "remove":
        s.disconnect(st, "Connection Terminated By Local Host (0x16)")
        st["paired"] = False
        s.save_state(st)
        print(f"[DEL] Device {s.MAC} AirPods Pro\nDevice has been removed")
        return
    if cmd in ("pair", "trust"):
        if cmd == "pair":
            st["paired"] = True
            s.save_state(st)
            print(f"Attempting to pair with {s.MAC}\n(the AirPods case is open with its button held)\n[CHG] Device {s.MAC} Paired: yes\nPairing successful")
        else:
            print(f"[CHG] Device {s.MAC} Trusted: yes\nChanging {s.MAC} trust succeeded")
        return
    if cmd in ("scan", "agent", "default-agent", "power"):
        print("ok")
        return
    if cmd == "connect":
        if not st.get("paired", True):
            die(f"Device {s.MAC} not available")
        if not st.get("bredr", True):
            die("Failed to connect: org.bluez.Error.NotAvailable br-connection-not-supported")
        if st["conn"]:
            print("Connection successful")
            return
        s.connect(st, incoming=False)
        s.save_state(st)
        print(f"Attempting to connect to {s.MAC}\n[CHG] Device {s.MAC} Connected: yes\nConnection successful")
        return
    if cmd == "disconnect":
        s.disconnect(st, "Connection Terminated By Local Host (0x16)")
        s.save_state(st)
        print(f"Attempting to disconnect from {s.MAC}\n[CHG] Device {s.MAC} Connected: no\nSuccessful disconnected")
        return
    if cmd == "show":
        print("Controller 10:2B:41:7E:22:90 (public)\n\tName: zenbook\n\tPowered: yes\n\tPairable: yes")
        return
    print(f"bluetoothctl: '{cmd}' is not available in this sandbox (try info, connect, disconnect, show)")


def btmon():
    if not os.path.exists(s.BTMON):
        die("btmon: no capture yet. Play audio or switch profiles first; btmon here replays the last capture.")
    print(open(s.BTMON).read(), end="")


def target_arg():
    for i, a in enumerate(ARGS):
        if a == "--target" and i + 1 < len(ARGS):
            return ARGS[i + 1]
        if a.startswith("--target="):
            return a.split("=", 1)[1]
    return None


def pw_play():
    st = s.load_state()
    target = target_arg() or (s.SINK if st["conn"] else "alsa_output")
    if target != s.SINK:
        return  # the laptop speakers; nothing to model
    s.play(st)


def write_wav(path, level_dbfs, seconds=2):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        amp = 0 if level_dbfs is None else 32767 * 10 ** (level_dbfs / 20)
        rnd = random.Random(7)
        w.writeframes(b"".join(struct.pack("<h", int(amp * rnd.uniform(-1, 1))) for _ in range(16000 * seconds)))


def pw_record():
    st = s.load_state()
    out = next((a for a in ARGS if not a.startswith("-") and a != target_arg()), None)
    if out is None:
        die("pw-record: missing output file")
    target = target_arg() or ("pods_input.a3047" if s.pods_microphone() != "off" and st["conn"] else s.SOURCE)
    if target.startswith("pods_input"):
        if st["conn"] is None or s.pods_microphone() == "off":
            die(f'pw-record: target "{target}" not found')
        st["mic_live"] = __import__("time").time()
        s.save_state(st)
        write_wav(out, -52)
        return
    outcome = s.record_hfp(st)
    if outcome == "failed":
        die(f'pw-record: target "{target}" not found')
    write_wav(out, -56 if outcome == "ok" else None)


def pactl():
    st = s.load_state()
    cmd = ARGS[0] if ARGS else ""
    if cmd == "set-card-profile" and len(ARGS) == 3:
        if ARGS[1] != s.CARD:
            die("Failure: No such entity")
        err = s.set_profile(st, ARGS[2])
        if err:
            die(err)
        return
    if cmd == "list" and len(ARGS) > 1 and ARGS[1] == "cards":
        if not st["conn"]:
            return
        print(f"Card #52\n\tName: {s.CARD}\n\tDriver: module-bluez5-device.c\n\tProfiles:")
        print("\t\ta2dp-sink: High Fidelity Playback (A2DP Sink, codec AAC) (sinks: 1, sources: 0, priority: 134, available: yes)")
        print("\t\ta2dp-sink-sbc: High Fidelity Playback (A2DP Sink, codec SBC) (sinks: 1, sources: 0, priority: 133, available: yes)")
        if s.hfp_enabled():
            print("\t\theadset-head-unit: Headset Head Unit (HSP/HFP, codec LC3-24kHz) (sinks: 1, sources: 1, priority: 7, available: yes)")
            print("\t\theadset-head-unit-msbc: Headset Head Unit (HSP/HFP, codec mSBC) (sinks: 1, sources: 1, priority: 6, available: yes)")
            print("\t\theadset-head-unit-cvsd: Headset Head Unit (HSP/HFP, codec CVSD) (sinks: 1, sources: 1, priority: 5, available: yes)")
        print(f"\t\toff: Off (sinks: 0, sources: 0, priority: 0, available: yes)\n\tActive Profile: {st['profile']}")
        return
    if cmd == "list" and len(ARGS) > 2 and ARGS[2] == "short":
        kind = ARGS[1]
        if kind == "sinks":
            print("61\talsa_output.platform-sound.HiFi__Speaker__sink\tPipeWire\ts16le 2ch 48000Hz\tSUSPENDED")
            if st["conn"]:
                print(f"7497\t{s.SINK}\tPipeWire\ts16le 2ch 48000Hz\tSUSPENDED")
        elif kind == "sources":
            print("62\talsa_input.platform-sound.HiFi__Mic__source\tPipeWire\ts16le 2ch 48000Hz\tSUSPENDED")
            if st["conn"] and s.pods_microphone() != "off":
                print("7419\tpods_input.a3047\tPipeWire\tfloat32le 1ch 64000Hz\tSUSPENDED")
            if st["conn"] and st["profile"].startswith("headset-head-unit"):
                print(f"7495\t{s.SOURCE}\tPipeWire\tfloat32le 1ch 48000Hz\tSUSPENDED")
        return
    if cmd == "get-default-sink":
        print(s.SINK if st["conn"] and st["profile"] == "a2dp-sink" else "alsa_output.platform-sound.HiFi__Speaker__sink")
        return
    die(f"pactl: '{' '.join(ARGS)}' is not available in this sandbox")


def unit_file(name):
    name = name if "." in name else name + ".service"
    for base in s.UNIT_DIRS:
        if os.path.isfile(os.path.join(base, name)):
            return name, os.path.join(base, name)
    return name, None


def wants_links(name):
    links = []
    for base in s.UNIT_DIRS:
        links += [w + "/" + name for w in sorted(__import__("glob").glob(base + "/*.wants")) if os.path.lexists(w + "/" + name)]
    return links


SYSTEM_ACTIVE = {"bluetooth.service", "systemd-journald.service", "dbus.service"}


def systemctl():
    args = [a for a in ARGS if not a.startswith("-")]
    if not args:
        die("systemctl: no command")
    cmd, names = args[0], args[1:]
    if "--user" in ARGS:  # user services (pipewire, wireplumber, podsd): nothing to model
        if cmd in ("is-active", "is-enabled"):
            print("active" if cmd == "is-active" else "enabled")
        return
    st = s.load_state()
    if cmd in ("daemon-reload", "list-units"):
        return
    if cmd == "list-unit-files":
        for base in s.UNIT_DIRS:
            for f in sorted(os.listdir(base)) if os.path.isdir(base) else []:
                if f.endswith((".service", ".timer", ".path")):
                    print(f"{f}  {'enabled' if wants_links(f) else 'disabled'}")
        return
    for raw in names:
        name, path = unit_file(raw)
        if name == "bluetooth.service":
            if cmd in ("restart", "start", "reload-or-restart", "try-restart"):
                s.disconnect(st, "Connection Terminated By Local Host (0x16)")
                if st["controller"]:
                    s.start_bluetoothd(st)
                s.save_state(st)
            elif cmd == "stop":
                s.disconnect(st, "Connection Terminated By Local Host (0x16)")
                s.save_state(st)
            elif cmd in ("is-active", "is-enabled"):
                print("active" if cmd == "is-active" and st["controller"] else "enabled")
            elif cmd == "status":
                print(f"● bluetooth.service - Bluetooth service\n     Active: {'active (running)' if st['controller'] else 'inactive (dead)'}")
            continue
        if cmd == "enable":
            if path is None:
                die(f"Failed to enable unit: Unit file {name} does not exist.")
            text = open(path).read()
            targets = __import__("re").findall(r"^(?:WantedBy|RequiredBy)\s*=\s*(.+)$", text, __import__("re").M)
            if not targets:
                print(f"The unit files have no installation config (WantedBy=, RequiredBy=...). {name} was not enabled.")
                continue
            for target in " ".join(targets).split():
                wants = os.path.join(s.UNIT_DIR, target + ".wants")
                os.makedirs(wants, exist_ok=True)
                link = os.path.join(wants, name)
                if not os.path.lexists(link):
                    os.symlink(os.path.relpath(path, wants), link)
                    print(f"Created symlink '{link}' → '{path}'.")
            if "--now" in ARGS:
                apply_unit(st, path)
        elif cmd == "disable":
            for link in wants_links(name):
                os.remove(link)
                print(f"Removed '{link}'.")
        elif cmd == "start" and path:
            apply_unit(st, path)
        elif cmd in ("stop", "restart", "reload"):
            pass
        elif cmd == "is-enabled":
            print("enabled" if wants_links(name) else ("disabled" if path else "not-found"))
        elif cmd == "is-active":
            print("inactive")
        elif cmd == "status":
            print(f"○ {name}\n     Loaded: {'loaded (' + path + ')' if path else 'not-found'}\n     Active: inactive (dead)")
        elif cmd == "cat" and path:
            print(f"# {path}\n" + open(path).read())
        elif cmd == "cat":
            die(f"No files found for {name}.")


def apply_unit(st, path):
    """Run what a oneshot unit would do right now."""
    phys, ptype = s.unit_tweaks([path])
    if phys is not None:
        st["phys"] = phys
    if ptype is not None and st["conn"]:
        s.change_ptype(st, ptype)
    s.save_state(st)


def hcitool():
    st = s.load_state()
    cmd = ARGS[0] if ARGS else ""
    if st["controller"] is None:
        die("Device is not available.")
    if cmd == "con":
        print("Connections:")
        if st["conn"]:
            c = st["conn"]
            print(f"\t{'<' if not c['incoming'] else '>'} ACL {s.MAC} handle {c['handle']} state 1 lm {'PERIPHERAL' if c['incoming'] else 'CENTRAL'} AUTH ENCRYPT")
        return
    if cmd == "cpt" and len(ARGS) >= 3:
        if not st["conn"] or ARGS[1].upper() != s.MAC:
            die("Not connected.")
        s.change_ptype(st, s.parse_ptype(ARGS[2]))
        s.save_state(st)
        return
    die("hcitool: in this sandbox, try `hcitool con` or `hcitool cpt <bdaddr> <packet types>` (hcitool is deprecated)")


def rfkill():
    st = s.load_state()
    cmd = ARGS[0] if ARGS else "list"
    kinds = {"bluetooth": "rfkill_bt", "wlan": "rfkill_wifi", "wifi": "rfkill_wifi", "0": "rfkill_wifi", "1": "rfkill_bt"}
    if cmd in ("list", ""):
        print(f"ID TYPE      DEVICE    SOFT      HARD\n 0 wlan      phy0   {'blocked' if st['rfkill_wifi'] else 'unblocked'} unblocked")
        print(f" 1 bluetooth hci0   {'blocked' if st['rfkill_bt'] else 'unblocked'} unblocked")
        return
    if cmd in ("block", "unblock") and len(ARGS) > 1:
        targets = ["rfkill_bt", "rfkill_wifi"] if ARGS[1] == "all" else [kinds.get(ARGS[1])]
        if None in targets:
            die(f"rfkill: invalid identifier: {ARGS[1]}")
        for key in targets:
            st[key] = cmd == "block"
        if st["rfkill_bt"]:
            s.disconnect(st, "Connection Terminated By Local Host (0x16)")
        elif cmd == "unblock" and "rfkill_bt" in targets and st["controller"] and not st["conn"]:
            s.connect(st, incoming=True)
        s.save_state(st)
        return
    die("rfkill: try list, block, unblock")


def reboot():
    s.boot()
    print("Rebooted the simulated laptop. The firmware was reloaded and the AirPods reconnected on their own.")


def pacman():
    pkgs = s.package_manifest()
    flags = ARGS[0] if ARGS else ""
    rest = ARGS[1:]
    if flags == "-Qo":
        for p in rest:
            real = os.path.realpath(p) if os.path.lexists(p) else p
            owner = next((n for n, info in pkgs.items() if p in info["files"] or real in info["files"]), None)
            if owner:
                print(f"{p} is owned by {owner} {pkgs[owner]['version']}")
            elif os.path.isdir(p) and any(f.startswith(p.rstrip('/') + '/') for i in pkgs.values() for f in i["files"]):
                print(f"{p}/ is owned by " + " ".join(n for n, i in pkgs.items() if any(f.startswith(p.rstrip('/') + '/') for f in i["files"])))
            else:
                die(f"error: No package owns {p}")
        return
    if flags in ("-Q", "-Qi", "-Si"):
        for n in rest or pkgs:
            if n not in pkgs:
                die(f"error: package '{n}' was not found")
            if flags == "-Q":
                print(f"{n} {pkgs[n]['version']}")
            else:
                print(f"Name            : {n}\nVersion         : {pkgs[n]['version']}\nDescription     : {pkgs[n]['desc']}\nRepository      : {pkgs[n]['repo']}\n")
        return
    if flags == "-Ql":
        for n in rest:
            for f in sorted(pkgs.get(n, {}).get("files", {})):
                print(f"{n} {f}")
        return
    if flags in ("-Qk", "-Qkk"):
        for n in rest or pkgs:
            bad = 0
            for f, digest in pkgs[n]["files"].items():
                if not os.path.isfile(f):
                    print(f"warning: {n}: {f} (No such file or directory)")
                    bad += 1
                elif flags == "-Qkk" and s.sha256(f) != digest:
                    print(f"warning: {n}: {f} (SHA256 checksum mismatch)")
                    bad += 1
            print(f"{n}: {len(pkgs[n]['files'])} total files, {bad} altered files")
        return
    if flags in ("-S", "-Syu", "-Su") :
        names = [n for n in rest if n in pkgs] or list(pkgs)
        for n in names:
            for f in pkgs[n]["files"]:
                os.makedirs(os.path.dirname(f), exist_ok=True)
                if os.path.lexists(f):
                    os.remove(f)
                shutil.copyfile(os.path.join(s.SIM, "pristine", f.lstrip("/")), f)
            print(f"(re)installed {n} {pkgs[n]['version']}")
        print("Firmware changes apply after a reboot.")
        return
    die(f"pacman: '{flags}' is not available in this sandbox (try -Qo, -Ql, -Qi, -Qkk, -S)")


def pods():
    cmd = ARGS[0] if ARGS else "status"
    if cmd == "set" and len(ARGS) == 3 and ARGS[1] == "microphone":
        if ARGS[2] not in ("auto", "always", "off"):
            die("microphone is one of auto, always, off")
        os.makedirs(os.path.dirname(s.PODS_SETTINGS), exist_ok=True)
        try:
            cur = json.load(open(s.PODS_SETTINGS))
        except (OSError, ValueError):
            cur = {"version": 1}
        cur["microphone"] = ARGS[2]
        json.dump(cur, open(s.PODS_SETTINGS, "w"))
        return
    if cmd == "status":
        st = s.load_state()
        mic = s.pods_microphone()
        live = __import__("time").time() - st.get("mic_live", 0) < s.MIC_HOLD_SEC
        state = "off" if mic == "off" else ("live" if live else "ready") if st["conn"] else "idle"
        exp = s.main_conf()["Experimental"]
        print(json.dumps({"connected": bool(st["conn"]), "device_name": "AirPods Pro", "model_name": "AirPods Pro 2 (USB-C)",
                          "advert_intake": "running" if exp else "unavailable (enable Experimental in /etc/bluetooth/main.conf)",
                          "case": {"available": exp, "level": 81 if exp else 0},
                          "microphone": mic, "mic": state, "mic_source": None if mic == "off" else "pods_input.a3047"}))
        return
    die("pods: try `pods status` or `pods set microphone auto|always|off`")


def strings():
    n = 4
    files = []
    it = iter(ARGS)
    for a in it:
        if a == "-n":
            n = int(next(it))
        elif not a.startswith("-"):
            files.append(a)
    for path in files:
        try:
            data = open(path, "rb").read()
        except OSError as e:
            print(f"strings: '{path}': {e.strerror}", file=sys.stderr)
            continue
        cur = bytearray()
        for b in data + b"\0":
            if 32 <= b < 127 or b == 9:
                cur.append(b)
            else:
                if len(cur) >= n:
                    print(cur.decode())
                cur.clear()


def uname():
    fields = {"-s": "Linux", "-n": s.HOST, "-r": s.KVER, "-v": "#1 SMP PREEMPT_DYNAMIC Omarchy", "-m": "aarch64",
              "-p": "unknown", "-i": "unknown", "-o": "GNU/Linux"}
    if not ARGS:
        print("Linux")
    elif "-a" in ARGS or "--all" in ARGS:
        print(" ".join(fields[k] for k in ("-s", "-n", "-r", "-v", "-m", "-o")))
    else:
        print(" ".join(fields.get(a, "") for a in ARGS if a in fields))


TOOLS = {"journalctl": journalctl, "dmesg": dmesg, "btmgmt": btmgmt, "bluetoothctl": bluetoothctl, "btmon": btmon,
         "pw-play": pw_play, "pw-record": pw_record, "pactl": pactl, "systemctl": systemctl, "reboot": reboot,
         "pacman": pacman, "pods": pods, "strings": strings, "hcitool": hcitool, "rfkill": rfkill, "uname": uname}

if __name__ == "__main__":
    import signal
    signal.signal(signal.SIGPIPE, signal.SIG_DFL)
    if TOOL not in TOOLS:
        die(f"unknown tool {TOOL}")
    TOOLS[TOOL]()
