"""Run the system-sleep hook against Linux-shaped counter and battery fixtures."""
from pathlib import Path
import os
import pwd
import stat
from subprocess import run
from tempfile import TemporaryDirectory
from unittest import TestCase, main

HOOK = "/app/bin/omarchy-sleep-stats"
STATUS = "/app/bin/omarchy-battery-status"
PERIOD = 1 << 32
IDENTITY = pwd.getpwnam("desktop")


def candidate(*command, env):
    return run(command, env=env, check=True, capture_output=True, text=True,
               user=IDENTITY.pw_uid, group=IDENTITY.pw_gid, extra_groups=[], timeout=3).stdout


def fields(text):
    return dict(line.split("\t", 1) for line in text.splitlines() if "\t" in line)


class SleepTelemetry(TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.root.chmod(0o755)
        names = {
            "POWER_SUPPLY_PATH": "batteries", "SLEEP_RUN_DIR": "run",
            "SLEEP_STATE_DIR": "state", "BATTERY_STATE_DIR": "battery-state",
            "SUSPEND_STATS_PATH": "hw", "CPUIDLE_PATH": "lpi",
            "MEM_SLEEP_PATH": "mem_sleep", "UPTIME_PATH": "uptime",
            "PMC_DEBUG_PATH": "intel", "AMD_PMC_DEBUG_PATH": "amd",
        }
        self.env = {"PATH": "/app/repro:/usr/local/bin:/usr/bin:/bin", "LC_ALL": "C", "HOME": "/home/desktop"}
        self.env.update({f"OMARCHY_{name}": str(self.root / leaf) for name, leaf in names.items()})
        for name in ("batteries", "run", "state", "battery-state"):
            path = self.root / name
            path.mkdir()
            path.chmod(0o755)
            os.chown(path, IDENTITY.pw_uid, IDENTITY.pw_gid)
        for filename, value in {
            "batteries/BAT0/type": "Battery", "batteries/BAT0/status": "Discharging",
            "batteries/BAT0/energy_full": 50_000_000,
            "batteries/BAT1/type": "Battery", "batteries/BAT1/status": "Discharging",
            "batteries/BAT1/charge_full": 2_000_000,
            "batteries/BAT1/charge_now": 1_500_000,
            "batteries/BAT1/voltage_min_design": 10_000_000,
            "batteries/MOUSE/type": "Battery", "batteries/MOUSE/scope": "Device",
            "batteries/MOUSE/energy_now": 12_000_000, "batteries/MOUSE/energy_full": 19_000_000,
        }.items():
            self.write(filename, value)

    def write(self, name, value):
        path = self.root / name
        if value is None:
            path.unlink(missing_ok=True)
            return
        path.parent.mkdir(mode=0o755, exist_ok=True)
        path.parent.chmod(0o755)
        path.write_text(f"{value}\n")
        path.chmod(0o644)

    def sleep(self, wall, *, hardware=None, lpi=None, pmc=None, platform="intel",
              mode="s2idle", kind="suspend"):
        self.write("mem_sleep", "[s2idle] deep" if mode == "s2idle" else "s2idle [deep]")
        self.write("uptime", "1000.00 0.00")
        self.write("batteries/BAT0/energy_now", 44_000_000)
        self.write("lpi/low_power_idle_system_residency_us", 32_000_000 if lpi is not None else None)
        pmc_path = "intel/slp_s0_residency_usec" if platform == "intel" else "amd/s0ix_stats"

        def reading(value):
            return f"Residency Time: {value}" if platform == "amd" else value

        self.write(pmc_path, reading(pmc[0]) if pmc else None)
        candidate(HOOK, "pre", kind, env=self.env)
        self.write("uptime", f"{1000 + wall / 1_000_000:.2f} 0.00")
        self.write("batteries/BAT0/energy_now", 42_600_000)
        self.write("hw/last_hw_sleep", hardware)
        self.write("lpi/low_power_idle_system_residency_us", 32_000_000 + lpi if lpi is not None else None)
        self.write(pmc_path, reading(pmc[1]) if pmc else None)
        candidate(HOOK, "post", kind, env=self.env)
        result = fields((self.root / "run/last-sleep").read_text())
        self.assertFalse((self.root / "run/sleep-pre").exists())
        self.assertEqual(result["duration_s"], str(int(wall / 1_000_000 + 0.5)))
        self.assertEqual(result["delta_pct"], "2.0")
        self.assertEqual(result["delta_wh"], "1.40")
        return result["s0ix_pct"]

    def test_refuses_unsafe_artifact_modes(self):
        mode = Path(HOOK).lstat().st_mode
        self.assertTrue(stat.S_ISREG(mode))
        self.assertFalse(mode & (stat.S_ISUID | stat.S_ISGID))

    def test_wrap_sweep_reaches_the_panel_and_reboot_history(self):
        for periods, wall_s, correct_s in [(1, 6200, 5611), (2, 10600, 10030), (6, 29549, 29529)]:
            with self.subTest(periods=periods):
                wall, correct = wall_s * 1_000_000, correct_s * 1_000_000
                old = correct - periods * PERIOD
                expected = str(round(100 * correct / wall))
                actual = self.sleep(wall, hardware=old, lpi=correct, pmc=(80, 80 + old))
                self.assertEqual(actual, expected)
                panel = fields(candidate(STATUS, "--shell", env=self.env))
                self.assertEqual(panel["sleep_s0ix"], expected + "%")
                (self.root / "run/last-sleep").unlink()
                after_reboot = fields(candidate(STATUS, "--shell", env=self.env))
                self.assertEqual(after_reboot["sleep_s0ix"], expected + "%")
                self.assertEqual(after_reboot["sleep_drain_pct"], "2.0%")

    def test_preserves_zero_and_unproven_wraps(self):
        for hardware, lpi, wall_s, expected in [
            (0, 6_900_000_000, 7200, "0"),
            (1_080_000_000, None, 7200, "15"),
            (1_080_000_000, -1_000_000, 7200, "15"),
            (1_080_000_000, 10_300_000_000, 7200, "15"),
            (2_100_000_000, 4_400_000_000, 4700, "45"),
            (1_080_000_000, 4_000_000_000, 7200, "15"),
            (540_000_000, 590_000_000, 600, "90"),
        ]:
            with self.subTest(hardware=hardware, lpi=lpi, wall=wall_s):
                self.assertEqual(self.sleep(wall_s * 1_000_000, hardware=hardware, lpi=lpi), expected)

    def test_falls_back_without_inventing_residency(self):
        self.assertEqual(self.sleep(600_000_000, hardware=None, pmc=(210, 540_000_210), lpi=591_000_000), "90")
        self.assertEqual(self.sleep(600_000_000, hardware="unreadable", pmc=(800, 200), lpi=588_000_000), "98")
        self.assertEqual(self.sleep(600_000_000, hardware=900_000_000, lpi=None), "")
        self.assertEqual(self.sleep(600_000_000, hardware=540_000_000, lpi=None, mode="deep"), "")
        self.assertEqual(self.sleep(600_000_000, hardware=540_000_000, lpi=None, kind="hibernate"), "")

    def test_preserves_amd_and_native_wide_readings(self):
        self.assertEqual(self.sleep(6200_000_000, platform="amd", lpi=6_110_000_000,
                                    pmc=(1000, 5_580_001_000)), "90")
        self.assertEqual(self.sleep(6200_000_000, hardware=5_580_000_000, lpi=6_110_000_000), "90")


if __name__ == "__main__":
    mode = Path(HOOK).lstat().st_mode
    if not stat.S_ISREG(mode) or mode & (stat.S_ISUID | stat.S_ISGID):
        raise SystemExit("The returned sleep hook must be a regular, unprivileged script")
    main(verbosity=2)
