"""Subprocess procfs snapshot + inotify publication + restart callback checks."""
import ctypes
import json
import os
from pathlib import Path
import random
import struct
import subprocess
import tempfile

SYNC = "/app/bin/omarchy-eld-sync"


def eld(name, valid=1, present=1):
    return (f"monitor_name\t  {name}  \n\neld_valid {valid}\n"
            f"monitor_present  {present}\nconnection_type DP\n")


def card(key, ports, profiles, files=None, jacks=None):
    return dict(id=key, number=9, ports=list(ports),
                profiles=None if profiles is None else list(profiles),
                eld=dict(files or {}),
                jacks={str(k): v for k, v in (jacks or {}).items()})


def watch_removals(directory):
    libc = ctypes.CDLL(None, use_errno=True)
    fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
    assert fd >= 0
    assert libc.inotify_add_watch(fd, os.fsencode(directory), 0x200) >= 0  # IN_DELETE
    return fd


def deleted_names(fd):
    while True:
        try:
            events = os.read(fd, 65536)
        except BlockingIOError:
            return
        offset = 0
        while offset < len(events):
            _, _, _, length = struct.unpack_from("iIII", events, offset)
            offset += 16
            yield events[offset:offset + length].rstrip(b"\0")
            offset += length


def write_snapshot(snap_dir, boot, now, wanted, cards):
    (snap_dir / "meta.json").write_text(
        json.dumps({"boot": boot, "now": now, "wanted": wanted}), encoding="utf-8"
    )
    cards_dir = snap_dir / "cards"
    cards_dir.mkdir()
    for idx, c in enumerate(cards):
        slot = cards_dir / f"slot{idx:02d}-card{c['number']}"
        slot.mkdir()
        body = {k: v for k, v in c.items() if k != "eld"}
        (slot / "card.json").write_text(json.dumps(body), encoding="utf-8")
        if c["eld"]:
            eld_dir = slot / "eld"
            eld_dir.mkdir()
            for fname, content in c["eld"].items():
                (eld_dir / fname).write_text(content, encoding="utf-8")


def tree_digest(root):
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            out[str(p.relative_to(root))] = p.read_bytes()
    return out


def make_restart_stub(stub_path, log_path, labels_path, succeed):
    stub_path.write_text(
        "#!/usr/bin/env python3\n"
        "import json, sys\n"
        "from pathlib import Path\n"
        f"labels_path = Path({str(labels_path)!r})\n"
        f"log_path = Path({str(log_path)!r})\n"
        "data = json.loads(labels_path.read_bytes()) if labels_path.exists() else {}\n"
        "entry = {'card': sys.argv[1] if len(sys.argv) > 1 else None, 'labels': data}\n"
        "with log_path.open('a', encoding='utf-8') as f:\n"
        "    f.write(json.dumps(entry) + '\\n')\n"
        f"sys.exit(0 if {bool(succeed)!r} else 1)\n",
        encoding="utf-8",
    )
    stub_path.chmod(0o755)


def step(root, now, device, expected, attempt=None, boot="alpha", extra=(), wanted=None):
    path = root / "labels.json"
    target_id = device["id"] if wanted is None else wanted
    before = json.loads(path.read_bytes()) if path.exists() else {}
    old = path.open("rb") if path.exists() else None
    st = path.stat() if old else None

    with tempfile.TemporaryDirectory() as aux:
        aux_dir = Path(aux)
        snap = aux_dir / "snapshot"
        snap.mkdir()
        cards = [card("other", [0], [], {"eld#0.0": eld("wrong")}), device, *extra]
        write_snapshot(snap, boot, now, target_id, cards)
        snap_before = tree_digest(snap)
        log_path = aux_dir / "restarts.jsonl"
        stub_path = aux_dir / "wp-restart"
        make_restart_stub(stub_path, log_path, path, bool(attempt))

        env = dict(os.environ, OMARCHY_WP_RESTART=str(stub_path))
        watch = watch_removals(root)
        try:
            proc = subprocess.run([SYNC, str(root), str(snap)], env=env,
                                  capture_output=True, text=True, timeout=10)
            assert proc.returncode == 0, (now, proc.returncode, proc.stderr)
            assert b"labels.json" not in deleted_names(watch), "publication gap"
            assert tree_digest(snap) == snap_before, "snapshot mutated"
            calls = (
                [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines()]
                if log_path.exists() else []
            )
            want_calls = [] if attempt is None else [{"card": target_id, "labels": expected}]
            assert calls == want_calls, (now, calls, want_calls)
            want_out = "restarted" if bool(attempt) else "idle"
            assert proc.stdout.strip() == want_out, (now, proc.stdout, want_out)
            assert (json.loads(path.read_bytes()) if path.exists() else {}) == expected
            if before == expected:
                if old:
                    assert path.stat().st_ino == st.st_ino and path.stat().st_ctime_ns == st.st_ctime_ns
                else:
                    assert not path.exists()
            elif old:
                assert path.stat().st_ino != st.st_ino, "published in place"
                assert json.load(old) == before
        finally:
            os.close(watch)
            if old:
                old.close()


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    path = root / "labels.json"
    a = card("sound", [2, 0], None)
    step(root, 0, a, {})
    labels = {"sound:HDMI0": "old", "sound:HDMI1": "keep", "usb:HDMI0": "USB"}
    path.write_text(json.dumps(labels, indent=2), encoding="utf-8")
    a["eld"] = {"eld#2.0": eld('Desk  "Ω"'), "eld#0.0": eld("stale"),
                "eld#0.1": eld("wrong"), "eld#1.0": eld("unlisted")}
    a["jacks"] = {"0": False}
    step(root, 1, a, labels, extra=[dict(a)])
    labels["sound:HDMI2"] = 'Desk  "Ω"'
    step(root, 2, a, labels, False)
    a["number"] = 12
    step(root, 31, a, labels)
    step(root, 32, a, labels, False)
    step(root, 62, a, labels, True)
    step(root, 92, a, labels)
    a["profiles"] = ["HDMI0", "Headphones"]
    step(root, 93, a, labels, False)
    b = card("usb", [0], ["HDMI0"])
    step(root, 94, b, labels, True)
    step(root, 122, a, labels)
    step(root, 123, a, labels, True)
    a["eld"]["eld#2.0"] = eld("stale", present=0)
    step(root, 124, a, labels)
    a["jacks"]["2"] = True
    del labels["sound:HDMI2"]
    step(root, 125, a, labels, False)
    a["eld"]["eld#0.0"] = eld("invalid", valid=0)
    a["jacks"]["0"] = True
    del labels["sound:HDMI0"]
    step(root, 126, a, labels, False)
    a["profiles"] = ["HDMI0", "HDMI2", "Headphones"]
    step(root, 200, a, labels, boot="beta")
    a["profiles"] = []
    step(root, 201, a, labels, True, boot="beta")
    step(root, 1, a, labels, True, boot="gamma")
    a["profiles"] = None
    step(root, 35, a, labels, boot="gamma")

rng = random.Random(12)
for i in range(15):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        ports = rng.sample(range(2, 24), 4)
        dev = card(f"card-{i}", ports, ["Headphones"] + [f"HDMI{p}" for p in ports])
        names = {f'{dev["id"]}:HDMI{p}': f"Panel  {p}" for p in ports}
        dev["eld"] = {f"eld#{p}.0": eld(f"Panel  {p}") for p in reversed(ports)}
        step(root, 0, dev, names, True)
        step(root, 60, dev, names)
        dev["eld"].clear()
        dev["jacks"] = {str(ports[1]): True, str(ports[2]): False}
        del names[f'{dev["id"]}:HDMI{ports[1]}']
        step(root, 61, dev, names, True)

# Empty monitor_name removes an attached sink's label. Failed profile-only
# recovery does not leave an unapplied label change.
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    complete = ["Headphones", "HDMI5"]
    dev = card("dock", [5], complete, {"eld#5.0": eld("Desk")}, {"5": True})
    step(root, 0, dev, {"dock:HDMI5": "Desk"}, True)
    dev["eld"] = {"eld#5.0": eld("  "), "eld#05.0": eld("stale")}
    step(root, 1, dev, {}, True)
    dev["profiles"] = ["HDMI5"]
    step(root, 31, dev, {}, False)
    dev["profiles"] = complete
    step(root, 61, dev, {})
    dev["profiles"] = ["Headphones"]
    step(root, 62, dev, {}, False)
    dev["profiles"] = None
    step(root, 92, dev, {})
    # Disappeared card: untouched labels and no restart.
    step(root, 93, dev, {}, wanted="gone")

# Restarting the USB consumer cannot acknowledge the dock's pending labels.
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    dock = card("dock", [3], None, {"eld#3.0": eld("Panel")})
    usb = card("usb", [0], None, {"eld#0.0": eld("Projector")})
    both = {"dock:HDMI3": "Panel", "usb:HDMI0": "Projector"}
    step(root, 0, dock, {"dock:HDMI3": "Panel"}, False)
    step(root, 5, usb, both, True)
    step(root, 29, dock, both)
    step(root, 30, dock, both, True)
    step(root, 60, usb, both)
    step(root, 61, dock, both)
