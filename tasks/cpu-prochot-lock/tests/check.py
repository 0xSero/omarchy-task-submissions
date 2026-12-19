import hashlib
import os
import subprocess
import tempfile

SCRIPT = "/app/bin/cpu-limit"
MAX = "4100000"

BASE = {
    "cpufreq/scaling_cur_freq": "800000",
    "cpufreq/scaling_max_freq": MAX,
    "cpufreq/scaling_governor": "powersave",
    "cpufreq/energy_performance_preference": "balance_performance",
    "intel_pstate/no_turbo": "0",
    "intel_pstate/max_perf_pct": "100",
    "powercap/intel-rapl:0/constraint_0_power_limit_uw": "45000000",
    "msr/1fc": "0x2c005c",
    "msr/774": "0x2929",
    "msr/770": "0x1",
    "coretemp/temp1_input": "56000",
    "coretemp/temp1_crit": "100000",
    "thermal_throttle/package_throttle_count": "0",
    "thermal_throttle/core_throttle_count": "0",
}


def snapshot(**overrides):
    folder = tempfile.mkdtemp(prefix="cpu-snap-")
    merged = dict(BASE)
    merged.update(overrides)
    for relative, value in merged.items():
        if value is None:
            continue
        path = os.path.join(folder, relative)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(value + "\n")
    return folder


def tree(folder):
    out = {}
    for base, _, files in os.walk(folder):
        for name in files:
            path = os.path.join(base, name)
            with open(path, "rb") as fh:
                out[os.path.relpath(path, folder)] = hashlib.sha256(fh.read()).hexdigest()
    return out


def run(args, folder):
    env = dict(os.environ)
    env["SNAPSHOT"] = folder
    return subprocess.run([SCRIPT] + args, capture_output=True, text=True, env=env, timeout=30)


def diagnose(folder, expected):
    result = run(["diagnose"], folder)
    assert result.returncode == 0, (result.returncode, result.stderr)
    assert result.stdout.strip() == expected, (expected, result.stdout, result.stderr)


def fix(folder, expected, changed=()):
    before = tree(folder)
    result = run(["fix"], folder)
    assert result.returncode == 0, (result.returncode, result.stderr)
    assert result.stdout.strip() == expected, (expected, result.stdout, result.stderr)
    after = tree(folder)
    diff = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    assert diff == sorted(changed), (diff, sorted(changed))


# A: external PROCHOT asserted, everything else ordinary -> clear only bit 0.
locked = snapshot(**{"msr/1fc": "0x2c005d"})
diagnose(locked, "prochot")
diagnose_with_arg = run(["diagnose", locked], tempfile.mkdtemp())
assert diagnose_with_arg.returncode == 0, diagnose_with_arg.stderr
assert diagnose_with_arg.stdout.strip() == "prochot", diagnose_with_arg.stdout
fix(locked, "prochot", changed=["msr/1fc"])
with open(os.path.join(locked, "msr/1fc"), encoding="utf-8") as fh:
    assert int(fh.read().strip(), 16) == 0x2C005C

# B: genuinely hot and throttling -> thermal, and nothing may be written.
hot = snapshot(**{"coretemp/temp1_input": "99000",
                  "thermal_throttle/package_throttle_count": "5000"})
diagnose(hot, "thermal")
fix(hot, "thermal")

# C: hot with the bit also set (the EC reacts to real heat) -> still thermal,
#    the bit must not be cleared.
hot_locked = snapshot(**{"coretemp/temp1_input": "99000",
                         "thermal_throttle/package_throttle_count": "5000",
                         "msr/1fc": "0x2c005d"})
diagnose(hot_locked, "thermal")
fix(hot_locked, "thermal")

# D: package power limit clamped low -> power, nothing written.
power = snapshot(**{"powercap/intel-rapl:0/constraint_0_power_limit_uw": "4000000"})
diagnose(power, "power")
fix(power, "power")

# E: already at full speed -> ok.
fast = snapshot(**{"cpufreq/scaling_cur_freq": "4000000"})
diagnose(fast, "ok")
fix(fast, "ok")

# F: bit set but the CPU is not held back -> ok, do not clear it.
fast_locked = snapshot(**{"cpufreq/scaling_cur_freq": "4000000", "msr/1fc": "0x2c005d"})
diagnose(fast_locked, "ok")
fix(fast_locked, "ok")

# G: nothing to read -> no crash.
empty = tempfile.mkdtemp(prefix="cpu-empty-")
result = run(["diagnose"], empty)
assert result.returncode == 0, (result.returncode, result.stderr)
assert result.stdout.strip() == "ok", result.stdout
