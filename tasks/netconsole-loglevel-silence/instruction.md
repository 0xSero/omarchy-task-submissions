Our headless Omarchy box sometimes hard-hangs and leaves nothing in its journal.
`/app/bin/configure-hang-telemetry.sh` is supposed to stream kernel errors to
another machine over netconsole and arm the hardware watchdog. It finishes
cleanly and says netconsole is enabled, and the target's `enabled` file does
read `1`. But when I emit a test `ERR` or `CRIT` kernel message, nothing shows
up in the receiver's log. The watchdog doesn't seem to be armed either.

Fix `/app/bin/configure-hang-telemetry.sh`. It is the only file that gets
deployed: changes you make by hand elsewhere are lost. It runs as root on
several headless hosts whose existing settings differ, and it may be run again
on a host that is already configured.

**Running it with no arguments** configures the host, then verifies it:

- Kernel messages of priority `ERR` and more severe (0-3) reach the receiver.
- `WARNING` and less severe (4-7) do not. UFW logs every blocked packet at
  priority 4, and that must not flood the receiver.
- Both hold right after the script runs and after a reboot, without running the
  script again. `omarchy-sysctl --system` stands in for the sysctl pass at boot.
- systemd's `RuntimeWatchdogSec` is set to between 15 and 120 seconds by a
  drop-in in `/app/sysroot/etc/systemd/system.conf.d/`. Write the value in
  seconds or minutes, such as `90s` or `2m`.

**Running it with `--verify`** only checks. It may emit test messages but must not
change any configuration. Verification, in both modes, must exit 0 when the
receiver is really getting what it should, and nonzero when it isn't: for
example, when errors don't arrive, when warnings do, or when the receiver is
down. Messages can go missing or leak through even when every setting looks
right. A pass from an earlier run, even a moment ago, must not hide a failure
now. `--verify` must finish within 3 seconds, pass or fail.

Leave these alone:

- `/app/sysroot/etc/default/limine` and
  `/app/sysroot/etc/sysctl.d/10-omarchy-defaults.conf`. Treat both as files that
  Omarchy manages: they must stay byte-for-byte unchanged, and their other
  settings must stay in effect (`quiet splash`, `vm.swappiness`,
  `fs.inotify.max_user_watches`).
- Other existing drop-ins, the netconsole target's addresses, and the
  receiver's configuration.
- Lines already in the receiver's log. They are evidence from earlier hangs.

There is no real kernel or network here. The host's files live under
`/app/sysroot`:

| Path or command | What it stands for |
| --- | --- |
| `/app/sysroot/etc`, `/app/sysroot/proc`, `/app/sysroot/sys` | The host's configuration, live sysctls and netconsole target (`sys/kernel/config/netconsole/lan/`) |
| `/app/sysroot/etc/netconsole-receiver.conf` | The receiving machine's listener |
| `/app/sysroot/var/log/netconsole-receiver.log` | What the receiving machine has logged |
| `/app/sysroot/var/log/kmsg.log` | The host's own kernel ring buffer |
| `kmsg-emit --pri 3 --msg "text"` | Emits a kernel message. Like UDP, it never reports a lost message. |
| `omarchy-sysctl --system` | Applies `/app/sysroot/etc/sysctl.d/*.conf`, as at boot |

The commands in `/usr/local/bin` work as intended and are not part of the fix.
