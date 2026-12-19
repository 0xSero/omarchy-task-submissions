A game running through Heroic/Proton on this Omarchy desktop was killed
mid-session. You saved a troubleshooting bundle before rebooting. Finish
`/app/bin/oomd-triage` so it reads the bundle and says what actually killed
it and why, instead of guessing. A sample bundle is in `/app/fixtures/sample`.

    oomd-triage [DIR]      one line on stdout; DIR defaults to $BUNDLE

The bundle may contain, and any file may be missing or empty:

    journal.txt     journalctl --user excerpt (systemd, systemd-oomd)
    kernel.log      dmesg excerpt (the kernel OOM killer)
    pressure/memory /proc/pressure/memory
    cgroup/<unit>/memory.current, memory.max

## Output (exactly one line, lowest case)

1. `kernel <process>` - the kernel OOM killer ran. Take the LAST line
   matching `Out of memory: Killed process <pid> (<process>)`. Keep
   `<process>` only if it matches `[A-Za-z0-9._+-]+`, otherwise print
   `unknown`.
2. `oomd <unit> <reason>` - systemd-oomd killed a unit. The unit is the one
   named at the start of the LAST line matching
   `<unit>: systemd-oomd killed <n> process(es) in this unit`.
   The reason comes from the matching
   `Marked <path> for killing due to memory used (...) / total (...)` line
   for that unit: `memory+swap` when it also mentions `swap used`, else
   `memory`. If no `Marked` line names that unit, use `memory`.
   `<unit>` must match `[A-Za-z0-9@_.:+-]+\.scope`, otherwise print `unknown`.
3. `ok` - neither happened.

The kernel check wins when both appear. Lines listing candidate cgroups
(`Considered N cgroups for killing`, `Path: ...`, `Swap Usage: ...`) are not
evidence of what was killed: oomd lists candidates before choosing one.

The command only reads the bundle and exits 0.
