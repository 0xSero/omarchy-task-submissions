This Omarchy touchscreen machine has no keyboard at the lock screen, so it is
unlocked over SSH with `/app/bin/omarchy-remote-unlock`. The script bind-mounts a
permissive PAM file over the lock screen's service, types a key and takes the bind
off again. `/app/bin/omarchy-remote-unlock-heal` runs at boot, and by hand, to clear
what a killed run left behind.

The lock screen has been found accepting **any** password several times:

- after a few runs were killed or overlapped, although the heal said it had removed
  the stale mount and exited 0
- after the SSH connection dropped during an unlock
- for a whole night, when the input device hung and `omarchy-keytap` never returned
- right after an unlock that reported success

Once it was the other way round. The fingerprint tool on this machine binds its own
PAM file over the same service, made from a copy of ours, and the heal removed it.

Repair both scripts so that this can't happen again:

- When either script exits 0, the lock screen's real PAM service is back and nothing
  of ours is left. If that can't be achieved, it says so with a non-zero status and
  a later run can still finish the job.
- Only SIGKILL may leave our bind behind, and the next heal or unlock recovers from
  it at once, whichever processes were killed.
- An unlock keeps the lock screen permissive for at most ten seconds. A healthy key
  press can take three.
- Binds and files that aren't ours are never removed or changed, and nothing is
  typed while one is in the way.
- Both scripts can be started at any moment, also during an unlock. They never disturb
  an unlock in progress. They give up within two seconds with a non-zero status.
- What already works stays as it is, including what the exit status of an unlock
  means for each lock state.

Only the two scripts are collected, so keep helpers inside them.

The container can't mount, so `mount`, `umount`, `mountpoint`,
`omarchy-hyprland-session-locked` and `omarchy-keytap` are stand-ins. They behave
like the real ones, including util-linux's exit codes and stacked binds, but
`/proc/self/mountinfo` doesn't show the binds. `/usr/local/lib/lock-sim` is their
source and lists the faults they can simulate. `lock-demo reset` restores a clean,
locked session.
