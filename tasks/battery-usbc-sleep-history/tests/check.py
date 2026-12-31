#!/usr/bin/env python3
"""Behavior checks for USB-C AC detection and sleep-history fallback."""

from __future__ import annotations

import os
import random
import shutil
import stat
import subprocess
import tempfile
import time
from pathlib import Path

SEED = 23059
BATTERY_STATUS = Path("/app/bin/omarchy-battery-status")
SLEEP_STATS = Path("/app/bin/omarchy-sleep-stats")


def fail(message: str, detail: str = "") -> None:
    text = message if not detail else f"{message}\n{detail}"
    raise AssertionError(text)


def parse_shell(output: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    for line in output.splitlines():
        if "\t" not in line:
            continue
        key, value = line.split("\t", 1)
        fields[key] = value
    return fields


def write_file(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def chmod_exec(path: Path) -> None:
    mode = path.stat().st_mode
    path.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class Harness:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.bin = root / "bin"
        self.power = root / "power"
        self.sleep_run = root / "sleep-run"
        self.sleep_state = root / "sleep-state"
        self.bat_state = root / "bat-state"
        self.mem_sleep = root / "mem_sleep"
        self.uptime = root / "uptime"
        self.bin.mkdir()
        self.power.mkdir()
        self.sleep_run.mkdir()
        self.sleep_state.mkdir()
        self.bat_state.mkdir()
        write_file(self.mem_sleep, "s2idle [deep]\n")
        write_file(self.uptime, "1000.00 0.00\n")
        self._write_stubs()

    def _write_stubs(self) -> None:
        upower = self.bin / "upower"
        write_file(
            upower,
            """#!/bin/bash
set -eu
if [[ ${1:-} == "-e" ]]; then
  printf '%s\\n' "${OMARCHY_TEST_UPOWER_DEVICE:-/org/freedesktop/UPower/devices/battery_BAT0}"
  exit 0
fi
if [[ ${1:-} == "-i" ]]; then
  cat <<INFO
  native-path:          ${OMARCHY_TEST_NATIVE_PATH:-BAT0}
  power supply:         yes
  state:                ${OMARCHY_TEST_STATE:-discharging}
  energy:               ${OMARCHY_TEST_ENERGY:-40.0} Wh
  energy-full:          ${OMARCHY_TEST_ENERGY_FULL:-50.0} Wh
  energy-rate:          ${OMARCHY_TEST_RATE:-8.0} W
  percentage:           ${OMARCHY_TEST_PERCENTAGE:-80}%
  charge-end-threshold: ${OMARCHY_TEST_THRESHOLD:-80}%
INFO
  exit 0
fi
exit 1
""",
        )
        i18n = self.bin / "omarchy-i18n"
        write_file(
            i18n,
            """#!/bin/bash
case "${1:-}" in
  battery.durationMinutes) printf '%sm\\n' "${2:-}" ;;
  battery.durationHours) printf '%sh\\n' "${2:-}" ;;
  battery.durationHoursMinutes) printf '%sh %sm\\n' "${2:-}" "${3:-}" ;;
  battery.statusLabel) printf 'Battery %s%%\\n' "${2:-}" ;;
  battery.holdingAt) printf 'holding at %s\\n' "${2:-}" ;;
  battery.fullyCharged) printf 'fully charged\\n' ;;
  battery.toFull) printf '%s to full\\n' "${2:-}" ;;
  battery.timeLeft) printf '%s left\\n' "${2:-}" ;;
  --number) printf '%s\\n' "${2:-}" ;;
  *) printf '%s\\n' "$*" ;;
esac
""",
        )
        chmod_exec(upower)
        chmod_exec(i18n)

    def add_supply(self, name: str, files: dict[str, str]) -> Path:
        directory = self.power / name
        directory.mkdir(parents=True, exist_ok=True)
        for key, value in files.items():
            write_file(directory / key, f"{value}\n")
        return directory

    def env(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        env = os.environ.copy()
        env["PATH"] = f"{self.bin}:{env.get('PATH', '')}"
        env["OMARCHY_POWER_SUPPLY_PATH"] = str(self.power)
        env["OMARCHY_SLEEP_RUN_DIR"] = str(self.sleep_run)
        env["OMARCHY_SLEEP_STATE_DIR"] = str(self.sleep_state)
        env["OMARCHY_BATTERY_STATE_DIR"] = str(self.bat_state)
        env["OMARCHY_MEM_SLEEP_PATH"] = str(self.mem_sleep)
        env["OMARCHY_UPTIME_PATH"] = str(self.uptime)
        env["OMARCHY_SUSPEND_STATS_PATH"] = str(self.root / "no-stats")
        env["OMARCHY_CPUIDLE_PATH"] = str(self.root / "no-cpuidle")
        env["OMARCHY_PMC_DEBUG_PATH"] = str(self.root / "no-pmc")
        env["OMARCHY_AMD_PMC_DEBUG_PATH"] = str(self.root / "no-amd")
        if extra:
            env.update(extra)
        return env

    def run_status(self, extra: dict[str, str] | None = None, ui: bool = False) -> str:
        cmd = [str(BATTERY_STATUS)]
        if not ui:
            cmd.append("--shell")
        result = subprocess.run(
            cmd,
            check=False,
            capture_output=True,
            text=True,
            env=self.env(extra),
        )
        if result.returncode != 0:
            fail("omarchy-battery-status failed", result.stderr or result.stdout)
        return result.stdout

    def sleep_cycle(self, pre_uptime: float, post_uptime: float) -> str:
        write_file(self.uptime, f"{pre_uptime:.2f} 0.00\n")
        pre = subprocess.run(
            [str(SLEEP_STATS), "pre", "suspend"],
            check=False,
            capture_output=True,
            text=True,
            env=self.env(),
        )
        if pre.returncode != 0:
            fail("omarchy-sleep-stats pre failed", pre.stderr or pre.stdout)
        write_file(self.uptime, f"{post_uptime:.2f} 0.00\n")
        post = subprocess.run(
            [str(SLEEP_STATS), "post", "suspend"],
            check=False,
            capture_output=True,
            text=True,
            env=self.env(),
        )
        if post.returncode != 0:
            fail("omarchy-sleep-stats post failed", post.stderr or post.stdout)
        last = self.sleep_run / "last-sleep"
        if not last.is_file():
            fail("omarchy-sleep-stats did not write last-sleep")
        return last.read_text(encoding="utf-8")

    def write_last_sleep(
        self,
        *,
        timestamp: int,
        mode: str,
        duration_s: int,
        ac_plugged: int,
        delta_pct: str,
        drain_pct_hr: str,
        drain_w: str,
        s0ix: str = "88",
    ) -> None:
        write_file(
            self.sleep_run / "last-sleep",
            "\n".join(
                [
                    f"timestamp\t{timestamp}",
                    f"mode\t{mode}",
                    f"duration_s\t{duration_s}",
                    f"ac_plugged\t{ac_plugged}",
                    f"delta_pct\t{delta_pct}",
                    "delta_wh\t1.50",
                    f"drain_pct_hr\t{drain_pct_hr}",
                    f"drain_w\t{drain_w}",
                    f"s0ix_pct\t{s0ix}",
                    "",
                ]
            ),
        )

    def write_history(self, rows: list[tuple]) -> None:
        lines = []
        for row in rows:
            lines.append("\t".join(str(part) for part in row))
        write_file(self.sleep_state / "sleep-history.tsv", "\n".join(lines) + "\n")


def duration_label(seconds: int) -> str:
    minutes = (seconds + 30) // 60
    if minutes < 60:
        return f"{minutes}m"
    if minutes % 60 == 0:
        return f"{minutes // 60}h"
    return f"{minutes // 60}h {minutes % 60}m"


def charging_upower(native: str, percentage: int, threshold: int) -> dict[str, str]:
    return {
        "OMARCHY_TEST_NATIVE_PATH": native,
        "OMARCHY_TEST_UPOWER_DEVICE": f"/org/freedesktop/UPower/devices/battery_{native}",
        "OMARCHY_TEST_STATE": "charging",
        "OMARCHY_TEST_ENERGY": "40.0",
        "OMARCHY_TEST_ENERGY_FULL": "50.0",
        "OMARCHY_TEST_RATE": "0.0",
        "OMARCHY_TEST_PERCENTAGE": str(percentage),
        "OMARCHY_TEST_THRESHOLD": str(threshold),
    }


def discharging_upower(native: str, percentage: int, threshold: int) -> dict[str, str]:
    return {
        "OMARCHY_TEST_NATIVE_PATH": native,
        "OMARCHY_TEST_UPOWER_DEVICE": f"/org/freedesktop/UPower/devices/battery_{native}",
        "OMARCHY_TEST_STATE": "discharging",
        "OMARCHY_TEST_ENERGY": "40.0",
        "OMARCHY_TEST_ENERGY_FULL": "50.0",
        "OMARCHY_TEST_RATE": "8.0",
        "OMARCHY_TEST_PERCENTAGE": str(percentage),
        "OMARCHY_TEST_THRESHOLD": str(threshold),
    }


def add_system_battery(
    harness: Harness,
    name: str,
    *,
    status: str,
    energy_now: int,
    threshold: int,
) -> None:
    harness.add_supply(
        name,
        {
            "type": "Battery",
            "present": "1",
            "status": status,
            "energy_now": str(energy_now),
            "energy_full": "50000000",
            "charge_control_end_threshold": str(threshold),
        },
    )


def expect_holding(harness: Harness, extra: dict[str, str], label: str) -> None:
    fields = parse_shell(harness.run_status(extra))
    if fields.get("state") != "holding":
        fail(f"{label}: expected charge holding", harness.run_status(extra))
    ui = harness.run_status(extra, ui=True)
    if "holding at" not in ui:
        fail(f"{label}: UI missed charge holding", ui)


def expect_not_holding(harness: Harness, extra: dict[str, str], label: str) -> None:
    output = harness.run_status(extra)
    fields = parse_shell(output)
    if fields.get("state") == "holding":
        fail(f"{label}: treated as AC/holding", output)


def expect_ac_plugged(last_sleep: str, expected: str, label: str) -> None:
    fields = parse_shell(last_sleep)
    if fields.get("ac_plugged") != expected:
        fail(f"{label}: expected ac_plugged={expected}", last_sleep)


def expect_sleep_duration(output: str, expected: str | None, label: str) -> dict[str, str]:
    fields = parse_shell(output)
    got = fields.get("sleep_duration")
    if expected is None:
        if "sleep_duration" in fields:
            fail(f"{label}: sleep drain should be blank", output)
    elif got != expected:
        fail(f"{label}: expected sleep_duration {expected}, got {got}", output)
    return fields


def check_mains_and_discharge(rng: random.Random) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        harness = Harness(Path(tmp))
        native = rng.choice(["BAT0", "BAT1"])
        mains = rng.choice(["AC", "ACAD"])
        threshold = 80
        add_system_battery(
            harness, native, status="Not charging", energy_now=40000000, threshold=threshold
        )
        harness.add_supply(mains, {"type": "Mains", "online": "1"})
        extra = charging_upower(native, 80, threshold)
        expect_holding(harness, extra, "Mains online still counts as AC")

        harness.add_supply(mains, {"type": "Mains", "online": "0"})
        add_system_battery(
            harness, native, status="Discharging", energy_now=40000000, threshold=threshold
        )
        extra = discharging_upower(native, 80, threshold)
        fields = parse_shell(harness.run_status(extra))
        if fields.get("state") != "discharging":
            fail("on-battery discharge state changed", harness.run_status(extra))


def check_usb_layouts(rng: random.Random) -> None:
    layouts = [
        {
            "mains": "qcom-battmgr-ac",
            "usb": "qcom-battmgr-usb",
            "usb_type": "USB",
            "usb_online": "1",
            "bat": "qcom-battmgr-bat",
            "label": "Qualcomm USB-C with Mains offline",
        },
        {
            "mains": rng.choice(["AC", "ADP1"]),
            "usb": rng.choice(["ucsi-source-psy-USBC000:001", "ucsi-source-psy-0"]),
            "usb_type": rng.choice(["USB", "USB_C", "USB_PD"]),
            "usb_online": "2",
            "bat": rng.choice(["BAT0", "macsmc-battery"]),
            "label": "USB-PD PPS online=2",
        },
        {
            "mains": "AC",
            "usb": "wireless-charger",
            "usb_type": "Wireless",
            "usb_online": "1",
            "bat": "BAT0",
            "label": "Wireless charger",
        },
    ]
    # Extra seeded USB type/name variants.
    for index in range(4):
        layouts.append(
            {
                "mains": rng.choice(["ACAD", "qcom-battmgr-ac", "ADP0"]),
                "usb": rng.choice(
                    ["qcom-battmgr-usb", "ucsi-source-psy-USBC000:001", "ucsi-source-psy-1"]
                ),
                "usb_type": rng.choice(["USB", "USB_C", "USB_DCP"]),
                "usb_online": rng.choice(["1", "2"]),
                "bat": rng.choice(["BAT0", "BAT1", "qcom-battmgr-bat"]),
                "label": f"seeded USB-C layout {index}",
            }
        )

    for layout in layouts:
        with tempfile.TemporaryDirectory() as tmp:
            harness = Harness(Path(tmp))
            threshold = rng.choice([80, 85])
            percentage = threshold
            add_system_battery(
                harness,
                layout["bat"],
                status="Not charging",
                energy_now=40000000,
                threshold=threshold,
            )
            harness.add_supply(layout["mains"], {"type": "Mains", "online": "0"})
            harness.add_supply(
                layout["usb"],
                {"type": layout["usb_type"], "online": layout["usb_online"]},
            )
            extra = charging_upower(layout["bat"], percentage, threshold)
            expect_holding(harness, extra, layout["label"])
            last = harness.sleep_cycle(1000.0, 4600.0)
            expect_ac_plugged(last, "1", layout["label"])
            # USB-C sleep is AC, so drain telemetry from that sleep must not appear
            # unless a prior qualifying battery sleep is restored from history.
            fields = parse_shell(harness.run_status(extra))
            if "sleep_duration" in fields:
                fail(f"{layout['label']}: USB-C sleep reported as battery drain", harness.run_status(extra))


def check_device_usb_and_discharge(rng: random.Random) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        harness = Harness(Path(tmp))
        native = "BAT0"
        threshold = 80
        add_system_battery(
            harness, native, status="Charging", energy_now=40000000, threshold=threshold
        )
        harness.add_supply("AC", {"type": "Mains", "online": "0"})
        harness.add_supply(
            "phone-usb",
            {"type": "USB", "online": "1", "scope": "Device"},
        )
        extra = charging_upower(native, 80, threshold)
        expect_not_holding(harness, extra, "Device-scoped USB must not count as AC")

        add_system_battery(
            harness, native, status="Discharging", energy_now=40000000, threshold=threshold
        )
        extra = discharging_upower(native, 77, threshold)
        write_file(harness.uptime, "1000.00 0.00\n")
        subprocess.run(
            [str(SLEEP_STATS), "pre", "suspend"],
            check=True,
            capture_output=True,
            text=True,
            env=harness.env(),
        )
        write_file(harness.power / native / "energy_now", "39000000\n")
        write_file(harness.uptime, "4600.00 0.00\n")
        subprocess.run(
            [str(SLEEP_STATS), "post", "suspend"],
            check=True,
            capture_output=True,
            text=True,
            env=harness.env(),
        )
        last = (harness.sleep_run / "last-sleep").read_text(encoding="utf-8")
        expect_ac_plugged(last, "0", "Device-scoped USB sleep stays on battery")

    with tempfile.TemporaryDirectory() as tmp:
        harness = Harness(Path(tmp))
        native = rng.choice(["BAT0", "BAT1"])
        threshold = 80
        add_system_battery(
            harness, native, status="Discharging", energy_now=42000000, threshold=threshold
        )
        harness.add_supply("AC", {"type": "Mains", "online": "0"})
        usb_type = rng.choice(["USB", "USB_C"])
        usb_online = rng.choice(["1", "2"])
        harness.add_supply("ucsi-source-psy-0", {"type": usb_type, "online": usb_online})
        extra = discharging_upower(native, 76, threshold)
        expect_not_holding(harness, extra, "USB online while discharging is not AC holding")
        write_file(harness.uptime, "2000.00 0.00\n")
        subprocess.run(
            [str(SLEEP_STATS), "pre", "suspend"],
            check=True,
            capture_output=True,
            text=True,
            env=harness.env(),
        )
        write_file(harness.power / native / "energy_now", "41000000\n")
        write_file(harness.uptime, "5600.00 0.00\n")
        subprocess.run(
            [str(SLEEP_STATS), "post", "suspend"],
            check=True,
            capture_output=True,
            text=True,
            env=harness.env(),
        )
        last = (harness.sleep_run / "last-sleep").read_text(encoding="utf-8")
        expect_ac_plugged(last, "0", "USB online while battery discharging is not AC")

    with tempfile.TemporaryDirectory() as tmp:
        harness = Harness(Path(tmp))
        native = "BAT0"
        threshold = 80
        add_system_battery(
            harness, native, status="Not charging", energy_now=40000000, threshold=threshold
        )
        harness.add_supply("AC", {"type": "Mains", "online": "0"})
        harness.add_supply(
            "phone-usb",
            {"type": "USB", "online": "1", "scope": "Device"},
        )
        harness.add_supply("ucsi-source-psy-USBC000:001", {"type": "USB", "online": "1"})
        extra = charging_upower(native, 80, threshold)
        expect_holding(harness, extra, "system USB still counts when a phone is also attached")


def check_sleep_history(rng: random.Random) -> None:
    now = int(time.time())
    duration = rng.choice([3600, 3660, 7200])
    expected = duration_label(duration)
    drain = rng.choice(["2.4", "3.1", "4.0"])
    watts = rng.choice(["1.2", "1.5", "1.8"])
    other_duration = 1800 if duration != 1800 else 2400
    other_label = duration_label(other_duration)

    def battery_harness(tmp: str) -> tuple[Harness, dict[str, str]]:
        harness = Harness(Path(tmp))
        native = "BAT0"
        add_system_battery(
            harness, native, status="Discharging", energy_now=40000000, threshold=80
        )
        harness.add_supply("AC", {"type": "Mains", "online": "0"})
        harness.add_supply("ucsi-source-psy-0", {"type": "USB", "online": "0"})
        return harness, discharging_upower(native, 80, 80)

    # Qualifying last-sleep wins over a different history row.
    with tempfile.TemporaryDirectory() as tmp:
        harness, extra = battery_harness(tmp)
        harness.write_last_sleep(
            timestamp=now - 60,
            mode="deep",
            duration_s=duration,
            ac_plugged=0,
            delta_pct=drain,
            drain_pct_hr=drain,
            drain_w=watts,
        )
        harness.write_history(
            [
                (now - 7200, "deep", other_duration, 0, "2.0", "1.00", "2.0", "1.1", "80"),
                (now - 60, "deep", duration, 0, drain, "1.50", drain, watts, "88"),
            ]
        )
        fields = expect_sleep_duration(
            harness.run_status(extra), expected, "qualifying last-sleep is used"
        )
        if fields.get("sleep_drain_pct_hr") != f"{drain}%/h":
            fail("qualifying last-sleep drain fields missing", harness.run_status(extra))

    # Short last-sleep falls back to a qualifying history row.
    with tempfile.TemporaryDirectory() as tmp:
        harness, extra = battery_harness(tmp)
        harness.write_last_sleep(
            timestamp=now - 30,
            mode="s2idle",
            duration_s=120,
            ac_plugged=0,
            delta_pct="0.2",
            drain_pct_hr="",
            drain_w="",
        )
        harness.write_history(
            [
                (now - 4000, "deep", duration, 0, drain, "1.50", drain, watts, "88"),
                (now - 30, "s2idle", 120, 0, "0.2", "0.10", "", "", ""),
            ]
        )
        expect_sleep_duration(
            harness.run_status(extra), expected, "short last-sleep falls back to history"
        )

    # AC last-sleep falls back to history.
    with tempfile.TemporaryDirectory() as tmp:
        harness, extra = battery_harness(tmp)
        harness.write_last_sleep(
            timestamp=now - 20,
            mode="deep",
            duration_s=duration,
            ac_plugged=1,
            delta_pct="0",
            drain_pct_hr="",
            drain_w="",
        )
        harness.write_history(
            [
                (now - 5000, "deep", duration, 0, drain, "1.50", drain, watts, "88"),
                (now - 20, "deep", duration, 1, "0", "0", "", "", ""),
            ]
        )
        expect_sleep_duration(
            harness.run_status(extra), expected, "AC last-sleep falls back to history"
        )

    # Missing last-sleep: last history line is AC/short, earlier qualifying remains.
    with tempfile.TemporaryDirectory() as tmp:
        harness, extra = battery_harness(tmp)
        harness.write_history(
            [
                (now - 8000, "deep", duration, 0, drain, "1.50", drain, watts, "88"),
                (now - 90, "deep", duration, 1, "0", "0", "", "", ""),
            ]
        )
        expect_sleep_duration(
            harness.run_status(extra),
            expected,
            "missing last-sleep skips a trailing AC history row",
        )

    with tempfile.TemporaryDirectory() as tmp:
        harness, extra = battery_harness(tmp)
        harness.write_history(
            [
                (now - 8000, "deep", duration, 0, drain, "1.50", drain, watts, "88"),
                (now - 40, "s2idle", 90, 0, "0.1", "0.05", "", "", ""),
            ]
        )
        expect_sleep_duration(
            harness.run_status(extra),
            expected,
            "missing last-sleep skips a trailing short history row",
        )

    # History older than 7 days is ignored.
    with tempfile.TemporaryDirectory() as tmp:
        harness, extra = battery_harness(tmp)
        harness.write_last_sleep(
            timestamp=now - 10,
            mode="s2idle",
            duration_s=60,
            ac_plugged=0,
            delta_pct="0.1",
            drain_pct_hr="",
            drain_w="",
        )
        harness.write_history(
            [(now - 8 * 86400, "deep", duration, 0, drain, "1.50", drain, watts, "88")]
        )
        expect_sleep_duration(
            harness.run_status(extra), None, "history older than 7 days is ignored"
        )

    # Nothing qualifies.
    with tempfile.TemporaryDirectory() as tmp:
        harness, extra = battery_harness(tmp)
        harness.write_last_sleep(
            timestamp=now - 10,
            mode="deep",
            duration_s=duration,
            ac_plugged=1,
            delta_pct="0",
            drain_pct_hr="",
            drain_w="",
        )
        harness.write_history(
            [
                (now - 100, "deep", duration, 1, "0", "0", "", "", ""),
                (now - 10, "s2idle", 45, 0, "0.1", "0.02", "", "", ""),
            ]
        )
        expect_sleep_duration(
            harness.run_status(extra), None, "no qualifying sleep leaves drain blank"
        )

    # Healthy reboot fallback: last-sleep missing, last history row qualifies.
    with tempfile.TemporaryDirectory() as tmp:
        harness, extra = battery_harness(tmp)
        harness.write_history(
            [(now - 120, "deep", duration, 0, drain, "1.50", drain, watts, "88")]
        )
        expect_sleep_duration(
            harness.run_status(extra),
            expected,
            "missing last-sleep still uses a qualifying history row",
        )

    # Prefer last-sleep over an older different qualifying history duration.
    with tempfile.TemporaryDirectory() as tmp:
        harness, extra = battery_harness(tmp)
        harness.write_last_sleep(
            timestamp=now - 15,
            mode="deep",
            duration_s=other_duration,
            ac_plugged=0,
            delta_pct="1.1",
            drain_pct_hr="2.2",
            drain_w="1.0",
        )
        harness.write_history(
            [(now - 9000, "deep", duration, 0, drain, "1.50", drain, watts, "88")]
        )
        expect_sleep_duration(
            harness.run_status(extra),
            other_label,
            "qualifying last-sleep is preferred over history",
        )


def check_composed_usbc_sleep_then_history(rng: random.Random) -> None:
    """USB-C AC detection and sleep-history fallback have to work together."""
    with tempfile.TemporaryDirectory() as tmp:
        harness = Harness(Path(tmp))
        native = rng.choice(["BAT0", "qcom-battmgr-bat"])
        usb = rng.choice(["qcom-battmgr-usb", "ucsi-source-psy-USBC000:001"])
        usb_type = rng.choice(["USB", "USB_C"])
        threshold = 80
        drain_start = 40000000
        drain_end = 38500000

        add_system_battery(
            harness, native, status="Discharging", energy_now=drain_start, threshold=threshold
        )
        harness.add_supply("qcom-battmgr-ac", {"type": "Mains", "online": "0"})
        harness.add_supply(usb, {"type": usb_type, "online": "0"})
        extra = discharging_upower(native, 80, threshold)
        write_file(harness.uptime, "1000.00 0.00\n")
        subprocess.run(
            [str(SLEEP_STATS), "pre", "suspend"],
            check=True,
            capture_output=True,
            text=True,
            env=harness.env(),
        )
        write_file(harness.power / native / "energy_now", f"{drain_end}\n")
        write_file(harness.uptime, "4600.00 0.00\n")
        subprocess.run(
            [str(SLEEP_STATS), "post", "suspend"],
            check=True,
            capture_output=True,
            text=True,
            env=harness.env(),
        )
        last = (harness.sleep_run / "last-sleep").read_text(encoding="utf-8")
        expect_ac_plugged(last, "0", "on-battery sleep records battery drain")
        battery_fields = expect_sleep_duration(
            harness.run_status(extra), "1h", "qualifying battery sleep is shown"
        )
        battery_drain = battery_fields.get("sleep_drain_pct")

        # Plug USB-C: Mains stays offline, pack is no longer discharging.
        add_system_battery(
            harness, native, status="Not charging", energy_now=drain_end, threshold=threshold
        )
        write_file(harness.power / usb / "online", "1\n")
        extra = charging_upower(native, 80, threshold)
        expect_holding(harness, extra, "USB-C plug-in reports holding")
        usb_last = harness.sleep_cycle(9000.0, 12600.0)
        expect_ac_plugged(usb_last, "1", "USB-C sleep is recorded as AC")
        fields = expect_sleep_duration(
            harness.run_status(extra),
            "1h",
            "USB-C sleep falls back to the last qualifying battery sleep",
        )
        if battery_drain and fields.get("sleep_drain_pct") != battery_drain:
            fail(
                "USB-C sleep replaced the previous battery drain figures",
                harness.run_status(extra),
            )

        # Brief lid close on battery must also keep the earlier drain figures.
        add_system_battery(
            harness, native, status="Discharging", energy_now=drain_end, threshold=threshold
        )
        write_file(harness.power / usb / "online", "0\n")
        extra = discharging_upower(native, 77, threshold)
        write_file(harness.uptime, "13000.00 0.00\n")
        subprocess.run(
            [str(SLEEP_STATS), "pre", "suspend"],
            check=True,
            capture_output=True,
            text=True,
            env=harness.env(),
        )
        write_file(harness.power / native / "energy_now", "38400000\n")
        write_file(harness.uptime, "13120.00 0.00\n")
        subprocess.run(
            [str(SLEEP_STATS), "post", "suspend"],
            check=True,
            capture_output=True,
            text=True,
            env=harness.env(),
        )
        expect_sleep_duration(
            harness.run_status(extra),
            "1h",
            "short lid close falls back to the last qualifying battery sleep",
        )


def main() -> None:
    if not BATTERY_STATUS.is_file() or not SLEEP_STATS.is_file():
        fail("missing battery-status or sleep-stats artifact")
    chmod_exec(BATTERY_STATUS)
    chmod_exec(SLEEP_STATS)

    rng = random.Random(SEED)
    check_mains_and_discharge(rng)
    check_usb_layouts(rng)
    check_device_usb_and_discharge(rng)
    check_sleep_history(rng)
    check_composed_usbc_sleep_then_history(rng)


if __name__ == "__main__":
    main()
