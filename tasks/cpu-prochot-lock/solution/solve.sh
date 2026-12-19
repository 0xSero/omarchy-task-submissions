#!/bin/bash
set -eu
cat > /app/bin/cpu-limit <<'PY'
#!/usr/bin/env python3
"""Read a CPU diagnostic snapshot and report or repair the active limiter."""
import os
import sys

LIMIT_RATIO = 0.9
THERMAL_MARGIN = 5000
LOW_POWER_UW = 15000000


def read(snapshot, relative):
    try:
        with open(os.path.join(snapshot, relative), encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return None


def number(snapshot, relative):
    value = read(snapshot, relative)
    if value is None:
        return None
    try:
        return int(float(value))
    except ValueError:
        return None


def msr(snapshot, relative):
    value = read(snapshot, relative)
    if value is None:
        return None
    try:
        return int(value, 16)
    except ValueError:
        return None


def diagnose(snapshot):
    current = number(snapshot, "cpufreq/scaling_cur_freq")
    maximum = number(snapshot, "cpufreq/scaling_max_freq")
    if current is not None and maximum and current >= LIMIT_RATIO * maximum:
        return "ok"

    temperature = number(snapshot, "coretemp/temp1_input")
    critical = number(snapshot, "coretemp/temp1_crit")
    package = number(snapshot, "thermal_throttle/package_throttle_count") or 0
    core = number(snapshot, "thermal_throttle/core_throttle_count") or 0
    if (temperature is not None and critical is not None
            and temperature >= critical - THERMAL_MARGIN and (package > 0 or core > 0)):
        return "thermal"

    control = msr(snapshot, "msr/1fc")
    if control is not None and control & 1:
        return "prochot"

    limit = number(snapshot, "powercap/intel-rapl:0/constraint_0_power_limit_uw")
    if limit is not None and limit < LOW_POWER_UW:
        return "power"

    return "ok"


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "diagnose"
    snapshot = sys.argv[2] if len(sys.argv) > 2 else os.environ.get("SNAPSHOT", ".")
    verdict = diagnose(snapshot)
    if mode == "fix" and verdict == "prochot":
        control = msr(snapshot, "msr/1fc")
        with open(os.path.join(snapshot, "msr/1fc"), "w", encoding="utf-8") as fh:
            fh.write("0x%x\n" % (control & ~1))
    print(verdict)


if __name__ == "__main__":
    main()
PY
chmod 755 /app/bin/cpu-limit
