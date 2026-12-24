#!/usr/bin/env python3
"""Adversarial & procedural verifier for battery-limit-sysfs-reconcile."""
import json
import os
import random
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

LIMIT_BIN = "/app/bin/omarchy-battery-limit"
STATUS_BIN = "/app/bin/omarchy-battery-status"

MOCK_BUSCTL = r'''#!/usr/bin/env python3
import json, os, pathlib, sys

state_file = pathlib.Path(os.environ["MOCK_UPOWER_STATE"])
log_file = pathlib.Path(os.environ["MOCK_CALL_LOG"])
sysfs_root = pathlib.Path(os.environ["OMARCHY_POWER_SUPPLY_PATH"])
data = json.loads(state_file.read_text())

args = sys.argv[1:]
if "--no-pager" in args and "tree" in args:
    for dev in data["devices"]:
        print(dev["path"])
    sys.exit(0)

if len(args) >= 5 and args[0] == "get-property":
    path, prop = args[2], args[4]
    dev = next((d for d in data["devices"] if d["path"] == path), None)
    if dev is None or prop not in dev["props"]:
        sys.exit(1)
    val = dev["props"][prop]
    if isinstance(val, bool):
        print(f"b {'true' if val else 'false'}")
    elif isinstance(val, int):
        print(f"u {val}")
    else:
        print(f's "{val}"')
    sys.exit(0)

if len(args) >= 7 and args[0] == "call" and args[4] == "EnableChargeThreshold":
    path = args[2]
    want = args[6] == "true"
    with open(log_file, "a") as f:
        f.write(json.dumps({"op": "EnableChargeThreshold", "path": path, "want": want}) + "\n")
    dev = next((d for d in data["devices"] if d["path"] == path), None)
    if dev is None:
        sys.exit(1)
    if dev.get("dbus_fail"):
        sys.exit(1)
    if dev.get("upower_lies"):
        # UPower claims it succeeded, but driver refuses to update sysfs.
        dev["props"]["ChargeThresholdEnabled"] = want
        state_file.write_text(json.dumps(data))
        sys.exit(0)
    dev["props"]["ChargeThresholdEnabled"] = want
    if dev.get("has_sysfs", True):
        native = dev["props"].get("NativePath", "")
        if native:
            end_file = sysfs_root / native / "charge_control_end_threshold"
            end_file.parent.mkdir(parents=True, exist_ok=True)
            target_end = dev["props"].get("ChargeEndThreshold", 80) if want else 100
            end_file.write_text(f"{target_end}\n")
    state_file.write_text(json.dumps(data))
    sys.exit(0)

sys.exit(1)
'''

MOCK_UPOWER = r'''#!/usr/bin/env python3
import json, os, pathlib, sys

state_file = pathlib.Path(os.environ["MOCK_UPOWER_STATE"])
data = json.loads(state_file.read_text())
args = sys.argv[1:]

if args == ["-e"]:
    for dev in data["devices"]:
        print(dev["path"])
    sys.exit(0)

if len(args) == 2 and args[0] == "-i":
    dev = next((d for d in data["devices"] if d["path"] == args[1]), None)
    if dev is None:
        sys.exit(1)
    p = dev["props"]
    lines = [
        f"  native-path:          {p.get('NativePath', '')}",
        f"  power supply:         {'yes' if p.get('PowerSupply') else 'no'}",
        f"  percentage:           {dev.get('percentage', 75)}%",
        f"  state:                {dev.get('state', 'charging')}",
    ]
    if p.get("ChargeThresholdSupported"):
        lines.append("  charge-threshold-supported: yes")
        if not dev.get("omit_upower_enabled"):
            lines.append(f"  charge-threshold-enabled:   {'yes' if p.get('ChargeThresholdEnabled') else 'no'}")
        if "ChargeStartThreshold" in p and not dev.get("omit_upower_thresholds"):
            lines.append(f"  charge-start-threshold:     {p['ChargeStartThreshold']}%")
        if "ChargeEndThreshold" in p and not dev.get("omit_upower_thresholds"):
            lines.append(f"  charge-end-threshold:       {p['ChargeEndThreshold']}%")
    else:
        lines.append("  charge-threshold-supported: no")
    print("\n".join(lines))
    sys.exit(0)

sys.exit(1)
'''

MOCK_SHELL = r'''#!/usr/bin/env python3
import json, os, pathlib, sys
with open(os.environ["MOCK_CALL_LOG"], "a") as f:
    f.write(json.dumps({"op": "omarchy-shell", "argv": sys.argv[1:]}) + "\n")
'''


class Harness:
    def __init__(self, tmp: Path, devices: list, has_once: bool = False):
        self.tmp = tmp
        self.mock_bin = tmp / "mock-bin"
        self.sysfs = tmp / "sys"
        self.state_dir = tmp / "state"
        self.state_file = tmp / "upower.json"
        self.log_file = tmp / "calls.jsonl"
        self.mock_bin.mkdir(parents=True, exist_ok=True)
        self.sysfs.mkdir(parents=True, exist_ok=True)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.log_file.write_text("")

        for name, body in [("busctl", MOCK_BUSCTL), ("upower", MOCK_UPOWER), ("omarchy-shell", MOCK_SHELL)]:
            p = self.mock_bin / name
            p.write_text(body)
            p.chmod(p.stat().st_mode | stat.S_IXUSR)

        for dev in devices:
            if dev.get("has_sysfs", True) and dev["props"].get("NativePath"):
                bdir = self.sysfs / dev["props"]["NativePath"]
                bdir.mkdir(parents=True, exist_ok=True)
                if "sysfs_end" in dev and dev["sysfs_end"] is not None:
                    (bdir / "charge_control_end_threshold").write_text(f"{dev['sysfs_end']}\n")
                if "sysfs_start" in dev and dev["sysfs_start"] is not None:
                    (bdir / "charge_control_start_threshold").write_text(f"{dev['sysfs_start']}\n")

        if has_once:
            (self.state_dir / "top-up-once").write_text("1700000000\n")

        self.state_file.write_text(json.dumps({"devices": devices}))
        self.env = {
            **os.environ,
            "PATH": f"{self.mock_bin}:/app/bin:/usr/local/bin:/usr/bin:/bin",
            "OMARCHY_POWER_SUPPLY_PATH": str(self.sysfs),
            "OMARCHY_BATTERY_STATE_DIR": str(self.state_dir),
            "MOCK_UPOWER_STATE": str(self.state_file),
            "MOCK_CALL_LOG": str(self.log_file),
        }

    def run_limit(self, *args):
        return subprocess.run([LIMIT_BIN, *args], env=self.env, capture_output=True, text=True)

    def run_status(self, *args):
        return subprocess.run([STATUS_BIN, *args], env=self.env, capture_output=True, text=True)

    def parse_kv(self, stdout: str) -> dict:
        out = {}
        for line in stdout.strip().splitlines():
            if "\t" in line:
                k, v = line.split("\t", 1)
                out[k] = v
        return out

    def calls(self):
        return [json.loads(l) for l in self.log_file.read_text().splitlines() if l.strip()]

    def clear_calls(self):
        self.log_file.write_text("")

    @property
    def once_exists(self):
        return (self.state_dir / "top-up-once").exists()


def make_dev(
    native,
    *,
    power_supply=True,
    supported=True,
    upower_enabled=False,
    sysfs_end=100,
    sysfs_start=None,
    has_sysfs=True,
    settings_mask=3,
    upower_end=80,
    upower_start=75,
    percentage=72,
    state="charging",
    upower_lies=False,
    dbus_fail=False,
    omit_upower_enabled=False,
    omit_upower_thresholds=False,
):
    props = {
        "NativePath": native,
        "PowerSupply": power_supply,
        "ChargeThresholdSupported": supported,
        "ChargeThresholdEnabled": upower_enabled,
        "ChargeThresholdSettingsSupported": settings_mask,
    }
    if upower_end is not None:
        props["ChargeEndThreshold"] = upower_end
    if upower_start is not None:
        props["ChargeStartThreshold"] = upower_start
    return {
        "path": f"/org/freedesktop/UPower/devices/battery_{native}",
        "props": props,
        "has_sysfs": has_sysfs,
        "sysfs_end": sysfs_end,
        "sysfs_start": sysfs_start,
        "percentage": percentage,
        "state": state,
        "upower_lies": upower_lies,
        "dbus_fail": dbus_fail,
        "omit_upower_enabled": omit_upower_enabled,
        "omit_upower_thresholds": omit_upower_thresholds,
    }


def check_case(name, fn):
    with tempfile.TemporaryDirectory() as td:
        fn(Path(td))
    print(f"PASS: {name}")


def test_peripheral_decoy_and_sysfs_lie(tmp):
    # Mouse sorts BEFORE BAT0; BAT0 has UPower claiming enabled=true while sysfs is 100.
    devs = [
        make_dev("hidpp_battery_0", power_supply=False, supported=True, upower_enabled=True, has_sysfs=False, percentage=33),
        make_dev("BAT0", power_supply=True, supported=True, upower_enabled=True, sysfs_end=100, percentage=81, upower_lies=True),
    ]
    h = Harness(tmp, devs)

    r = h.run_limit("status")
    assert r.returncode == 0 and r.stdout.strip() == "off", f"expected off, got rc={r.returncode} out={r.stdout!r}"

    rs = h.run_status("--shell")
    assert rs.returncode == 0, rs.stderr
    kv = h.parse_kv(rs.stdout)
    assert kv.get("native_path") == "BAT0", f"picked wrong battery: {kv}"
    assert kv.get("percentage") == "81", f"wrong percentage: {kv}"
    assert kv.get("limit_state") == "off", f"trusted UPower lie over sysfs=100: {kv}"

    # Non-shell status must not claim "Holding at 80%" when sysfs is 100.
    rplain = h.run_status()
    assert rplain.returncode == 0 and "Holding" not in rplain.stdout, f"false holding text: {rplain.stdout!r}"

    # Enabling must fail non-zero because driver refuses write (sysfs stays 100),
    # and must NOT notify shell or touch mouse battery.
    r_on = h.run_limit("on")
    assert r_on.returncode != 0, "on succeeded despite sysfs staying at 100"
    calls = h.calls()
    assert not any("hidpp" in c.get("path", "") for c in calls), f"touched peripheral battery: {calls}"
    assert not any(c["op"] == "omarchy-shell" for c in calls), f"notified shell on failure: {calls}"


def test_driver_refusal_preserves_once_marker(tmp):
    # Battery is currently ON (sysfs=80), driver refuses disabling (sysfs stays 80).
    # Running `off` or `once` must fail AND must not create/delete top-up-once or notify shell.
    devs = [make_dev("BAT0", upower_enabled=True, sysfs_end=80, upower_lies=True)]
    h = Harness(tmp, devs, has_once=False)
    r = h.run_limit("once")
    assert r.returncode != 0, "once should fail when driver refuses disable"
    assert not h.once_exists, "created top-up-once even though disable failed"
    assert not any(c["op"] == "omarchy-shell" for c in h.calls()), "notified shell after failure"

    # Conversely, if top-up-once already exists and `on` fails (sysfs stays 100), keep marker intact!
    devs2 = [make_dev("BAT0", upower_enabled=False, sysfs_end=100, upower_lies=True)]
    h2 = Harness(tmp / "sub", devs2, has_once=True)
    r2 = h2.run_limit("on")
    assert r2.returncode != 0, "on should fail when driver refuses enable"
    assert h2.once_exists, "deleted top-up-once even though enable failed"
    assert not any(c["op"] == "omarchy-shell" for c in h2.calls()), "notified shell after failure"


def test_dual_battery_mixed_toggle_and_once(tmp):
    devs = [
        make_dev("hidpp_kb", power_supply=False, supported=True, upower_enabled=False, has_sysfs=False),
        make_dev("BAT0", upower_enabled=True, sysfs_end=80),
        make_dev("BAT1", upower_enabled=False, sysfs_end=100),
    ]
    h = Harness(tmp, devs)

    # 1 of 2 enabled -> mixed
    assert h.run_limit("status").stdout.strip() == "mixed"

    # toggle from mixed -> enables both, state becomes on, notifies shell
    r = h.run_limit("toggle")
    assert r.returncode == 0, r.stderr
    assert h.run_limit("status").stdout.strip() == "on"
    assert (h.sysfs / "BAT0" / "charge_control_end_threshold").read_text().strip() == "80"
    assert (h.sysfs / "BAT1" / "charge_control_end_threshold").read_text().strip() == "80"
    assert any(c["op"] == "omarchy-shell" for c in h.calls())

    # once -> disables both, writes marker, status == once, status --shell agrees
    h.clear_calls()
    r = h.run_limit("once")
    assert r.returncode == 0, r.stderr
    assert h.once_exists
    assert h.run_limit("status").stdout.strip() == "once"
    kv = h.parse_kv(h.run_status("--shell").stdout)
    assert kv.get("limit_state") == "once", f"status --shell disagreed on once: {kv}"

    # toggle from once -> turns off and clears marker (does NOT jump straight to on)
    r = h.run_limit("toggle")
    assert r.returncode == 0, r.stderr
    assert not h.once_exists, "toggle from once left stale top-up-once marker"
    assert h.run_limit("status").stdout.strip() == "off"
    kv2 = h.parse_kv(h.run_status("--shell").stdout)
    assert kv2.get("limit_state") == "off", f"status --shell disagreed on off: {kv2}"

    # toggle from off -> turns on
    r = h.run_limit("toggle")
    assert r.returncode == 0, r.stderr
    assert h.run_limit("status").stdout.strip() == "on"
    kv3 = h.parse_kv(h.run_status("--shell").stdout)
    assert kv3.get("limit_state") == "on", f"status --shell disagreed on on: {kv3}"


def test_firmware_only_mode_fallback(tmp):
    # Firmware-only conservation mode (settings_mask == 4, no sysfs file, upower -i omits enabled)
    devs = [
        make_dev(
            "macsmc_battery",
            upower_enabled=True,
            has_sysfs=False,
            sysfs_end=None,
            settings_mask=4,
            upower_end=None,
            upower_start=None,
            omit_upower_enabled=True,
            omit_upower_thresholds=True,
        )
    ]
    h = Harness(tmp, devs)

    r = h.run_limit("status", "--shell")
    assert r.returncode == 0, r.stderr
    lkv = h.parse_kv(r.stdout)
    assert lkv.get("state") == "on" and lkv.get("mode") == "firmware" and lkv.get("supported") == "1", lkv

    rs = h.run_status("--shell")
    assert rs.returncode == 0, rs.stderr
    skv = h.parse_kv(rs.stdout)
    assert skv.get("limit_mode") == "firmware" and skv.get("limit_state") == "on", skv

    # Switch to once on firmware-only laptop
    assert h.run_limit("once").returncode == 0
    assert h.run_limit("status").stdout.strip() == "once"
    skv2 = h.parse_kv(h.run_status("--shell").stdout)
    assert skv2.get("limit_state") == "once" and skv2.get("limit_mode") == "firmware", skv2


def test_unsupported_only_peripherals(tmp):
    devs = [
        make_dev("hidpp_mouse", power_supply=False, supported=True, upower_enabled=True, has_sysfs=False),
        make_dev("BAT0", power_supply=True, supported=False, upower_enabled=False, has_sysfs=False),
    ]
    h = Harness(tmp, devs)
    assert h.run_limit("status").stdout.strip() == "unsupported"
    lkv = h.parse_kv(h.run_limit("status", "--shell").stdout)
    assert lkv.get("state") == "unsupported" and lkv.get("supported") == "0", lkv
    assert h.run_limit("on").returncode != 0


def test_randomized_rl_topologies(tmp):
    rng = random.Random(20261224)
    for trial in range(12):
        sub = tmp / f"trial_{trial}"
        n_sys = rng.choice([1, 2, 3])
        n_periph = rng.randint(0, 2)
        firmware = (n_sys == 1 and rng.random() < 0.35)
        devs = []
        for i in range(n_periph):
            devs.append(
                make_dev(
                    f"hidpp_dev_{i}",
                    power_supply=False,
                    supported=rng.choice([True, False]),
                    upower_enabled=rng.choice([True, False]),
                    has_sysfs=False,
                )
            )
        sys_states = []
        for i in range(n_sys):
            enabled = rng.choice([True, False])
            sys_states.append(enabled)
            end_cap = rng.choice([75, 80, 85])
            # Inject UPower disagreement on sysfs batteries half the time!
            upower_claim = (not enabled) if (not firmware and rng.random() < 0.5) else enabled
            devs.append(
                make_dev(
                    f"BAT{i}",
                    power_supply=True,
                    supported=True,
                    upower_enabled=upower_claim,
                    has_sysfs=not firmware,
                    sysfs_end=(end_cap if enabled else 100) if not firmware else None,
                    settings_mask=4 if firmware else 3,
                    upower_end=None if firmware else end_cap,
                    omit_upower_enabled=firmware,
                    omit_upower_thresholds=firmware,
                )
            )
        rng.shuffle(devs)
        has_once = rng.choice([True, False])
        h = Harness(sub, devs, has_once=has_once)

        n_on = sum(sys_states)
        if n_on == n_sys:
            expected = "on"
        elif n_on > 0:
            expected = "mixed"
        elif has_once:
            expected = "once"
        else:
            expected = "off"

        got = h.run_limit("status").stdout.strip()
        assert got == expected, f"trial {trial}: expected {expected}, got {got} (sys_states={sys_states}, once={has_once})"

        # Single-battery topologies must agree between limit status and status --shell
        if n_sys == 1:
            skv = h.parse_kv(h.run_status("--shell").stdout)
            assert skv.get("limit_state") == expected, f"trial {trial}: status --shell {skv} != {expected}"

        # Action sequence: on -> once -> toggle -> toggle
        assert h.run_limit("on").returncode == 0
        assert h.run_limit("status").stdout.strip() == "on"
        assert not h.once_exists
        assert h.run_limit("once").returncode == 0
        assert h.run_limit("status").stdout.strip() == "once"
        assert h.once_exists
        assert h.run_limit("toggle").returncode == 0
        assert h.run_limit("status").stdout.strip() == "off"
        assert not h.once_exists
        assert h.run_limit("toggle").returncode == 0
        assert h.run_limit("status").stdout.strip() == "on"


def main():
    check_case("peripheral_decoy_and_sysfs_lie", test_peripheral_decoy_and_sysfs_lie)
    check_case("driver_refusal_preserves_once_marker", test_driver_refusal_preserves_once_marker)
    check_case("dual_battery_mixed_toggle_and_once", test_dual_battery_mixed_toggle_and_once)
    check_case("firmware_only_mode_fallback", test_firmware_only_mode_fallback)
    check_case("unsupported_only_peripherals", test_unsupported_only_peripherals)
    check_case("randomized_rl_topologies", test_randomized_rl_topologies)
    print("ALL CHECKS PASSED")


if __name__ == "__main__":
    main()
