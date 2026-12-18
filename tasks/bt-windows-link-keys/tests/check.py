"""Verify bt-sync-windows-keys on the user's export and on generated ones."""

import json
import random
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, "/tests")
from scenario import Case  # noqa: E402

BLUEZ = Path("/var/lib/bluetooth")
SCRIPT = Path("/usr/local/bin/bt-sync-windows-keys")
LOG = Path("/var/log/systemctl.log")


def fail(stage, message):
    print(f"FAIL ({stage}): {message}")
    sys.exit(1)


def parse(text):
    sections, current = {}, None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            current = sections.setdefault(line[1:-1], {})
        elif "=" in line and current is not None:
            k, v = line.split("=", 1)
            current[k.strip()] = v.strip()
    return sections


def compare(stage, adapter, before, expected):
    for device, text in before.items():
        info = BLUEZ / adapter / device / "info"
        if not info.is_file():
            fail(stage, f"{device}/info is missing")
        if info.stat().st_mode & 0o077:
            fail(stage, f"{device}/info is readable by others (mode {oct(info.stat().st_mode & 0o777)})")
        got, want = parse(info.read_text()), parse(text)
        if expected[device] is not None:
            want["LinkKey"]["Key"] = expected[device]
            got_key = got.get("LinkKey", {}).get("Key", "")
            if got_key.upper() != expected[device]:
                fail(stage, f"{device} has link key {got_key}, expected {expected[device]}")
            got.setdefault("LinkKey", {})["Key"] = got_key.upper()
        if got != want:
            changed = sorted(s for s in set(got) | set(want) if got.get(s) != want.get(s))
            fail(stage, f"{device}: pairing data changed outside the link key (sections {changed})")
    extra = {p.name for p in (BLUEZ / adapter).iterdir() if p.is_dir()} - set(before)
    if extra:
        fail(stage, f"devices were added to BlueZ: {sorted(extra)}")


def restarts():
    if not LOG.exists():
        return 0
    return sum(1 for line in LOG.read_text().splitlines()
               if line.split()[1:2] in (["restart"], ["try-restart"], ["reload-or-restart"])
               and any(w.startswith("bluetooth") for w in line.split()[2:]))


def run(stage, reg):
    result = subprocess.run([str(SCRIPT), str(reg)], capture_output=True, text=True, timeout=30)
    if result.returncode != 0:
        fail(stage, f"the script exited {result.returncode}: {result.stderr.strip()[-300:]}")


if not SCRIPT.is_file():
    fail("setup", f"{SCRIPT} does not exist")
SCRIPT.chmod(0o755)

# 1. The user's machine, as the agent left it.
data = json.loads(Path("/tests/expected.json").read_text())
compare("the current export", data["adapter"], data["before"], data["expected"])
print("ok: the current export")

# 2. Fresh machines with new exports.
for seed in range(48):
    rng = random.Random(seed)
    if seed < 40:
        case = Case(rng)
    else:  # already in sync: nothing may change and nothing may restart
        kinds = ["same", "linux-only", "le", "windows-only", "other-adapter"]
        case = Case(rng, devices=[{"kind": k, "name": f"Device {i}", "dual_mode": rng.random() < 0.5}
                                  for i, k in enumerate(rng.sample(kinds, rng.randrange(1, 6)))])
    stage = f"generated case {seed} (Current={case.current})"
    shutil.rmtree(BLUEZ, ignore_errors=True)
    adapter_dir = BLUEZ / case.adapter
    adapter_dir.mkdir(parents=True)
    (adapter_dir / "settings").write_text("[General]\nDiscoverable=false\n")
    for device, text in case.bluez.items():
        (adapter_dir / device).mkdir(mode=0o700)
        (adapter_dir / device / "info").write_text(text)
        (adapter_dir / device / "info").chmod(0o600)
    reg = Path(f"/tmp/case-{seed}.reg")
    reg.write_bytes(case.export().encode())
    LOG.write_text("")

    run(stage, reg)
    compare(stage, case.adapter, case.bluez, case.expected)
    needs_change = any(case.expected[d] is not None and
                       parse(t).get("LinkKey", {}).get("Key") != case.expected[d]
                       for d, t in case.bluez.items())
    if restarts() != (1 if needs_change else 0):
        fail(stage, f"bluetooth restarted {restarts()} times, expected {1 if needs_change else 0}")

    run(stage + ", second run", reg)
    compare(stage + ", second run", case.adapter, case.bluez, case.expected)
    if restarts() != (1 if needs_change else 0):
        fail(stage + ", second run", "bluetooth was restarted although nothing changed")
print("ok: 48 generated cases")
