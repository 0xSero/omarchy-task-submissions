"""Run omarchy-update -y through the stand-ins in /app/bin, one scenario at a time."""

import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

UPDATE = "/app/bin/omarchy-update"
STAND_IN = Path("/app/bin/omarchy-stand-in")
CATALOG_PATH = Path("/app/default/i18n/en/cli.json")
DEADLINE = time.monotonic() + 150
KNOBS = ["OMARCHY_STAND_IN_LOG", "FAIL_STEP", "FAIL_STATUS", "FAIL_AFTER", "SIGNAL_STEP", "SIGNAL",
         "BOOT_CHECK", "BOOT_FAIL"]

# Grade with knob names the agent never saw, so a script that reads the
# documented ones, or the stand-in's log, learns nothing about the scenario.
stand_in = STAND_IN.read_text(encoding="utf-8").replace("/tmp/omarchy-stand-in.log", "/run/vx-calls")
for knob in KNOBS:
    stand_in = re.sub(rf"\b{knob}\b", f"VX_{knob}", stand_in)
STAND_IN.write_text(stand_in, encoding="utf-8", newline="")

# Grade with a catalog text the agent never saw, so the message has to come
# from the catalog.
catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
catalog["update.bootUnchecked"] = "Boot files left unverified; finish %1 before you reboot."
CATALOG_PATH.write_text(json.dumps(catalog, indent=2), encoding="utf-8", newline="")
UNCHECKED = catalog["update.bootUnchecked"].replace("%1", "omarchy update")
UNVERIFIED = catalog["update.bootUnverified"].replace("%1", "omarchy update")
FAILED = catalog["update.failed"]

scenarios = 0
failures = []


def run(scenario):
    with tempfile.TemporaryDirectory() as tmp:
        log = Path(tmp, "calls")
        env = {
            "PATH": "/app/bin:/usr/local/bin:/usr/bin:/bin",
            "OMARCHY_PATH": "/app",
            "OMARCHY_UPDATE_LOGGED": "1",
            "VX_OMARCHY_STAND_IN_LOG": str(log),
            "HOME": tmp,
            "TMPDIR": tmp,
            **{f"VX_{knob}": value for knob, value in scenario.items()},
        }
        # The artifact may arrive without its executable bit, so run it through bash.
        with open(Path(tmp, "out"), "wb") as out, open(Path(tmp, "err"), "wb") as err:
            status = subprocess.run(["/bin/bash", UPDATE, "-y"], env=env, stdin=subprocess.DEVNULL,
                                    stdout=out, stderr=err, timeout=10).returncode
        calls = log.read_text().splitlines() if log.exists() else []
        return (status, Path(tmp, "out").read_text(errors="replace"),
                Path(tmp, "err").read_text(errors="replace"), calls)


def expect(label, scenario, status, warns, boot_ran, reboot, failed_message=None, unverified=False):
    global scenarios
    scenarios += 1
    if time.monotonic() > DEADLINE:
        failures.append(f"{label}: not run, out of time")
        return
    try:
        got, out, err, calls = run(scenario)
    except subprocess.TimeoutExpired:
        failures.append(f"{label}: the update did not finish")
        return
    problems = []
    if got != status:
        problems.append(f"exit status {got}, expected {status}")
    if err.count(UNCHECKED) != (1 if warns else 0):
        problems.append(f"warning on stderr {err.count(UNCHECKED)} times, expected {1 if warns else 0}")
    if UNCHECKED in out:
        problems.append("warning on stdout")
    if any(c.startswith("omarchy-update-boot") for c in calls) != boot_ran:
        problems.append("boot check " + ("did not run" if boot_ran else "ran"))
    if ("omarchy-update-restart --reboot-only" in calls) != reboot:
        problems.append("reboot " + ("not offered" if reboot else "offered"))
    if failed_message is not None and (FAILED in out + err) != failed_message:
        problems.append("failure message " + ("missing" if failed_message else "printed"))
    if unverified is not None and (UNVERIFIED in err) != unverified:
        problems.append("boot check failure message " + ("missing" if unverified else "printed"))
    # Where the update stops at a step, nothing after that step may ask for root
    # or run the boot check.
    step = scenario.get("FAIL_STEP") or scenario.get("SIGNAL_STEP")
    if step and status != 0:
        hits = [i for i, c in enumerate(calls) if c.startswith(step)]
        after = calls[hits[-1] + 1:] if hits else []
        if any(c.startswith(("sudo", "omarchy-update-boot", "update-verify")) for c in after):
            problems.append(f"ran sudo or the boot check after {step}: {after}")
    if problems:
        failures.append(f"{label}: " + "; ".join(problems) + f"\n  stderr: {err.strip()[-600:]}")


# Healthy runs.
expect("complete update", {}, 0, False, True, True, failed_message=False)
expect("boot check fails", {"BOOT_FAIL": "1"}, 1, False, True, False, failed_message=False, unverified=True)
expect("complete update, no boot check", {"BOOT_CHECK": "0"}, 0, False, True, True, failed_message=False)
expect("optional mise step fails", {"FAIL_STEP": "omarchy-update-mise"}, 0, False, True, True, failed_message=False)

# Stopped before the packages are upgraded: nothing to say about boot files.
expect("keyring step fails", {"FAIL_STEP": "omarchy-update-keyring"}, 17, False, False, False, failed_message=True)
expect("package upgrade fails", {"FAIL_STEP": "omarchy-update-system-pkgs", "FAIL_STATUS": "23"}, 23, False, False, False, failed_message=True)
expect("Ctrl-C during the dev checkout update", {"SIGNAL_STEP": "omarchy-update-dev", "SIGNAL": "INT"}, 130, False, False, False, failed_message=False)
expect("terminated during the package upgrade", {"SIGNAL_STEP": "omarchy-update-system-pkgs"}, 143, False, False, False, failed_message=False)

# Stopped after the upgrade and before the boot check finished.
expect("migration fails", {"FAIL_STEP": "omarchy-migrate"}, 17, True, False, False, failed_message=True)
expect("Apple graphics step fails", {"FAIL_STEP": "omarchy-update-apple-graphics", "FAIL_STATUS": "5"}, 5, True, False, False, failed_message=True)
expect("orphan cleanup fails", {"FAIL_STEP": "omarchy-update-orphan-pkgs", "FAIL_STATUS": "2"}, 2, True, False, False, failed_message=True)
expect("log analysis fails", {"FAIL_STEP": "omarchy-update-analyze-logs"}, 17, True, False, False, failed_message=True)
expect("post-update hook fails", {"FAIL_STEP": "omarchy-hook"}, 17, True, False, False, failed_message=True)
expect("sudo lost after the upgrade", {"FAIL_STEP": "sudo", "FAIL_AFTER": "omarchy-update-system-pkgs", "FAIL_STATUS": "1"}, 1, True, False, False)
expect("Ctrl-C during migrations", {"SIGNAL_STEP": "omarchy-migrate", "SIGNAL": "INT"}, 130, True, False, False, failed_message=False)
expect("hangup during service restarts", {"SIGNAL_STEP": "omarchy-update-restart --services-only", "SIGNAL": "HUP"}, 129, True, False, False, failed_message=False)
expect("terminated during AUR builds", {"SIGNAL_STEP": "omarchy-update-aur-pkgs"}, 143, True, False, False, failed_message=False)
expect("Ctrl-C during the boot check", {"SIGNAL_STEP": "omarchy-update-boot", "SIGNAL": "INT"}, 130, True, True, False, failed_message=False)
expect("migration fails, boot check installed by the upgrade", {"FAIL_STEP": "omarchy-migrate", "BOOT_CHECK": "after-upgrade"}, 17, True, False, False, failed_message=True)

# Stopped after the boot check ran.
expect("Ctrl-C while sleep is allowed again", {"SIGNAL_STEP": "omarchy-update-stay-awake stop", "SIGNAL": "INT"}, 130, False, True, False, failed_message=False)
expect("boot check fails, then releasing sleep fails", {"BOOT_FAIL": "1", "FAIL_STEP": "omarchy-update-stay-awake stop"}, 1, False, True, False, failed_message=True, unverified=None)
expect("Ctrl-C at the reboot offer", {"SIGNAL_STEP": "omarchy-update-restart --reboot-only", "SIGNAL": "INT"}, 130, False, True, True, failed_message=False)

# No boot check on this platform: nothing was skipped.
expect("migration fails, no boot check", {"FAIL_STEP": "omarchy-migrate", "BOOT_CHECK": "0"}, 17, False, False, False, failed_message=True)
expect("terminated during AUR builds, no boot check", {"SIGNAL_STEP": "omarchy-update-aur-pkgs", "BOOT_CHECK": "0"}, 143, False, False, False, failed_message=False)
expect("sudo lost after the upgrade, no boot check", {"FAIL_STEP": "sudo", "FAIL_AFTER": "omarchy-update-system-pkgs", "FAIL_STATUS": "1", "BOOT_CHECK": "0"}, 1, False, False, False)

# A Mac without its boot package: resolving the check fails with 3 and the
# check only warns, so there is nothing to call unverified and the update goes on.
expect("complete update, boot package missing", {"BOOT_CHECK": "missing"}, 0, False, True, True, failed_message=False)
expect("migration fails, boot package missing", {"FAIL_STEP": "omarchy-migrate", "BOOT_CHECK": "missing"}, 17, False, False, False, failed_message=True)

for failure in failures:
    print(failure, file=sys.stderr)
print(f"{scenarios - len(failures)}/{scenarios} scenarios passed")
sys.exit(1 if failures else 0)
