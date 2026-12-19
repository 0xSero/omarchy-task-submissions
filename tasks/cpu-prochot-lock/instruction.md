Everything on this Omarchy laptop feels sluggish: the CPU sits at 800 MHz
(its minimum) even with load on it, while temperatures are ordinary and the
power profile, governor and frequency limits all look normal.

A diagnostic snapshot of the machine has been captured into a directory.
Finish `/app/bin/cpu-limit` so it reads that snapshot, names the real limiter
and applies the minimal fix. A sample snapshot is in `/app/fixtures/sample`.

    cpu-limit diagnose [DIR]   name the limiter, one word on stdout
    cpu-limit fix [DIR]        diagnose, then repair it; prints the same word

`DIR` defaults to `$SNAPSHOT`. Files may be missing; treat them as unknown
and never crash. Exit status is 0 on success.

## Snapshot layout (paths relative to DIR)

    cpufreq/scaling_cur_freq                     kHz
    cpufreq/scaling_max_freq                    kHz
    cpufreq/scaling_governor
    cpufreq/energy_performance_preference
    intel_pstate/no_turbo                       0 or 1
    intel_pstate/max_perf_pct
    powercap/intel-rapl:0/constraint_0_power_limit_uw
    msr/1fc                                     MSR_POWER_CTL, hex like 0x2c005d
    msr/774                                     HWP request, hex
    msr/770                                     HWP capabilities, hex
    coretemp/temp1_input                        millidegrees C
    coretemp/temp1_crit                         millidegrees C
    thermal_throttle/package_throttle_count      since boot
    thermal_throttle/core_throttle_count         since boot

## The words (exactly one, lowercase, on stdout)

Evaluate in this order:

1. `ok` - the CPU is running at 90% or more of `scaling_max_freq` (or the
   current frequency is unknown): it is not being held back.
2. `thermal` - the temperature is within 5 C of `temp1_crit` and a throttle
   counter is above zero: heat is the real limiter, whatever else looks odd.
3. `prochot` - bit 0 of `msr/1fc` is set: an external signal (battery,
   adapter or embedded controller) is pinning the CPU.
4. `power` - the package power limit is below 15 W.
5. `ok` - nothing above applies.

## The fix

- `prochot`: clear bit 0 of `msr/1fc`, keeping every other bit, and write it
  back as `0x` hex. Touch no other file.
- Every other word: change nothing.
- The governor, power profile and frequency limits are already sane; changing
  them is not a fix.
