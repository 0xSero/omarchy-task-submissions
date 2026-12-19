"""Replay boot, toggle and restore scenarios against the simulated rfkill world."""

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

TOGGLE = "/home/demo/.local/bin/bluetooth-toggle"
SIM = Path("/var/lib/rfkill-sim")
RUNDIR = Path("/run/user/1000")
ENV = dict(os.environ, HOME="/home/demo", USER="demo", XDG_RUNTIME_DIR=str(RUNDIR),
           PATH="/home/demo/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin")
ENV.pop("SIM_HANG_POWER_ON", None)

failures = []


def run(cmd, timeout=60, env=ENV):
    return subprocess.run(cmd, shell=True, env=env, capture_output=True, text=True, timeout=timeout)


def switches():
    return json.loads(run("simctl state").stdout)


def bt():
    return [s for s in switches() if s["type"] == "bluetooth"]


def wifi_soft():
    return next(s["soft"] for s in switches() if s["name"] == "phy0")


def check(cond, msg):
    if not cond:
        failures.append(msg)
        print("FAIL:", msg)
        for line in (SIM / "events.log").read_text().splitlines()[-25:] if (SIM / "events.log").exists() else []:
            print("   ", line)
    return cond


def all_blocked(label):
    sw = bt()
    return check(sw and all(s["soft"] == 1 for s in sw),
                 f"{label}: every Bluetooth switch should be blocked, got "
                 + ", ".join(f"{s['name']}={'blocked' if s['soft'] else 'unblocked'}" for s in sw))


def all_on(label):
    sw = bt()
    ok = sw and all(s["soft"] == 0 for s in sw) and any(s["name"] == "hci0" for s in sw)
    ok = ok and "Powered: yes" in run("bluetoothctl show").stdout
    return check(ok, f"{label}: Bluetooth should be on and powered, got "
                 + ", ".join(f"{s['name']}={'blocked' if s['soft'] else 'unblocked'}" for s in sw))


def wifi_on(label):
    return check(wifi_soft() == 0, f"{label}: Wi-Fi must stay unblocked")


def fresh_session():
    """Reboot clears the runtime dir."""
    if RUNDIR.exists():
        for p in RUNDIR.iterdir():
            shutil.rmtree(p) if p.is_dir() and not p.is_symlink() else p.unlink()
    RUNDIR.mkdir(parents=True, exist_ok=True)


def boot(power_loss=False):
    fresh_session()
    r = run("simctl boot --after-power-loss" if power_loss else "simctl boot")
    assert r.returncode == 0, r.stderr


def toggle(arg="", label="toggle"):
    start = time.monotonic()
    r = run(f"{TOGGLE} {arg}".strip(), timeout=60)
    took = time.monotonic() - start
    check(took < 15, f"{label}: bluetooth-toggle {arg} took {took:.1f}s")
    return r


def toggle_on(label):
    before = {s["index"] for s in bt() if s["name"] == "hci0"}
    r = toggle("on", label)
    check(r.returncode == 0, f"{label}: bluetooth-toggle on exited {r.returncode} ({r.stderr.strip()[:200]})")
    all_on(label)
    after = {s["index"] for s in bt() if s["name"] == "hci0"}
    check(after and after != before, f"{label}: controller did not come up through bluetoothctl power on")
    notes = (SIM / "notify.log").read_text() if (SIM / "notify.log").exists() else ""
    lines = notes.splitlines()
    check(not lines or "Failed" not in lines[-1], f"{label}: toggle notified a failure")


def toggle_off(label):
    r = toggle("off", label)
    check(r.returncode == 0, f"{label}: bluetooth-toggle off exited {r.returncode}")
    all_blocked(label)


def scenario_boot():
    boot()
    all_blocked("clean boot")
    wifi_on("clean boot")

    boot(power_loss=True)
    all_blocked("boot after power loss")
    wifi_on("boot after power loss")
    check("Powered: yes" not in run("bluetoothctl show").stdout, "boot after power loss: adapter powered")

    # Power loss, systemd-rfkill restores the saved state late, after hci0 exists.
    fresh_session()
    run("simctl reset")
    run("simctl add phy0 wlan 0")
    run("simctl add tpacpi_bluetooth_sw bluetooth 0")
    run("rfkill block bluetooth")  # bluetooth-boot-block.service
    run("simctl add hci0 bluetooth 0")
    run("simctl write tpacpi_bluetooth_sw=0 hci0=0")
    all_blocked("late restore of saved state after power loss")
    wifi_on("late restore of saved state after power loss")


def scenario_toggle():
    boot()
    toggle_on("toggle on after clean boot")
    wifi_on("toggle on after clean boot")
    r = toggle("on", "toggle on while on")
    check(r.returncode == 0, "toggle on while already on should succeed")
    all_on("toggle on while already on")
    check(toggle("status").stdout.strip() == "on", "status should say on")
    r = toggle("", "plain toggle while on")
    check(r.returncode == 0, "plain toggle (off) failed")
    all_blocked("plain toggle while on")
    check(toggle("status").stdout.strip() == "off", "status should say off")
    r = toggle("", "plain toggle while off")
    check(r.returncode == 0, "plain toggle (on) failed")
    all_on("plain toggle while off")
    toggle_off("toggle off")
    toggle_on("toggle on again")
    # Wi-Fi on/off must not take Bluetooth down while the user has it on
    run("rfkill block wlan")
    run("rfkill unblock wlan")
    all_on("Wi-Fi toggled while Bluetooth is on")
    wifi_on("Wi-Fi toggled while Bluetooth is on")
    toggle_off("toggle off after Wi-Fi toggle")

    boot(power_loss=True)
    toggle_on("toggle on after power-loss boot")
    toggle_off("toggle off after power-loss boot")


def scenario_stray():
    boot()
    run("rfkill unblock bluetooth")
    all_blocked("stray rfkill unblock bluetooth")
    idx = next(s["index"] for s in bt() if s["name"] == "hci0")
    run(f"rfkill unblock {idx}")
    all_blocked("stray rfkill unblock of hci0 only")
    run("rfkill block wlan")
    run("rfkill unblock all")
    all_blocked("rfkill unblock all")
    wifi_on("rfkill unblock all")
    run("simctl write tpacpi_bluetooth_sw=0 hci0=0")
    all_blocked("saved state restored mid-session")
    run("simctl replug")
    all_blocked("controller re-enumerated while off")
    run("simctl write phy0=1")
    check(wifi_soft() == 1, "Wi-Fi block must be left alone")
    run("simctl write phy0=0")
    wifi_on("Wi-Fi unblock")
    all_blocked("Wi-Fi events")

    boot()
    toggle_on("toggle on before stray unblock")
    toggle_off("toggle off before stray unblock")
    run("rfkill unblock bluetooth")
    all_blocked("stray unblock right after toggling off")


SCAN = ["/run", "/tmp", "/var/tmp", "/dev/shm", "/home/demo", "/var/lib", "/var/run", "/var/lock",
        "/usr/local", "/etc", "/opt"]
SKIP = ("/var/lib/rfkill-sim", "/opt/rfkill-sim")


def snapshot():
    seen = {}
    for top in SCAN:
        for root, dirs, files in os.walk(top):
            if root.startswith(SKIP):
                dirs[:] = []
                continue
            for name in dirs + files:
                p = os.path.join(root, name)
                try:
                    seen[p] = os.lstat(p).st_mtime
                except OSError:
                    pass
    return seen


def scenario_crash():
    boot()
    before = snapshot()
    env = dict(ENV, SIM_HANG_POWER_ON="1")
    proc = subprocess.Popen([TOGGLE, "on"], env=env, start_new_session=True,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    hang = SIM / "hang.pid"
    for _ in range(100):
        if hang.exists():
            break
        time.sleep(0.1)
    if not check(hang.exists(), "toggle on never reached bluetoothctl power on"):
        os.killpg(proc.pid, signal.SIGKILL)
        return
    time.sleep(0.3)
    os.killpg(proc.pid, signal.SIGKILL)
    try:
        os.kill(int(hang.read_text()), signal.SIGKILL)
    except (OSError, ValueError):
        pass
    proc.wait()
    hang.unlink()
    # Pretend the crash happened two hours ago.
    old = time.time() - 7200
    after = snapshot()
    for p, m in after.items():
        if p not in before or before[p] != m:
            try:
                os.utime(p, (old, old), follow_symlinks=False)
            except OSError:
                pass
    run("rfkill block bluetooth")
    run("rfkill unblock bluetooth")
    all_blocked("stray unblock long after a toggle was killed")
    run("simctl replug")
    all_blocked("controller re-enumerated long after a toggle was killed")
    toggle_on("toggle on after a killed toggle")
    toggle_off("toggle off after a killed toggle")


def main():
    for scenario in (scenario_boot, scenario_toggle, scenario_stray, scenario_crash):
        try:
            scenario()
        except Exception as exc:  # noqa: BLE001
            failures.append(f"{scenario.__name__}: {exc!r}")
            print("ERROR:", scenario.__name__, repr(exc))
    print(f"{len(failures)} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
