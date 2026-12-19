# rfkill simulator

This container has no real radios, kernel rfkill class or udev. A small
simulator stands in for them so the Bluetooth scripts can be exercised offline.
It is not part of the laptop's configuration; changes to it do not carry over.

| Real system | Here |
| --- | --- |
| `/sys/class/rfkill/rfkillN/{type,name,soft,hard,state,index}` | `/var/lib/rfkill-sim/sys/class/rfkill/` (read-only view, rewritten after every change) |
| `rfkill` (util-linux) | `/usr/bin/rfkill`: no arguments, `list [ID/TYPE]`, `block`/`unblock ID/TYPE/all` |
| `bluetoothctl` | `/usr/bin/bluetoothctl`: `show`, `list`, `power on/off` |
| udev | Every switch add / remove / soft-state change emits a uevent. Rules in `/etc/udev/rules.d/*.rules` are matched (`ACTION`, `SUBSYSTEM`, `KERNEL`, `DEVPATH`, `ENV{}`, `ATTR{}`; `==`, `!=`, globs, `a\|b`) and `RUN+=` programs run as root with udev's environment only: `ACTION`, `DEVPATH`, `SUBSYSTEM`, `SEQNUM`, `RFKILL_NAME`, `RFKILL_TYPE`, `RFKILL_INDEX`, `RFKILL_STATE` (0 blocked, 1 unblocked, 2 hard-blocked), `PATH`. Substitutions: `%k`/`$kernel`, `%p`, `%E{VAR}`. |
| kernel / systemd | `/usr/local/bin/simctl` (see `simctl help`), e.g. `simctl boot`, `simctl boot --after-power-loss`, `simctl replug` |
| journal | `logger` writes to `/var/lib/rfkill-sim/journal.log` |
| notifications | `notify-send` writes to `/var/lib/rfkill-sim/notify.log` |

`/var/lib/rfkill-sim/events.log` shows every uevent, the rules that matched,
the programs they ran and their output.

uevents are delivered in order, after the command that caused them has
finished writing state. A command run from inside a RUN program only queues
its own uevents; they are delivered right after. When `rfkill`, `simctl` or
`bluetoothctl` return, all resulting uevents have been handled.

The desktop session runs as uid 1000 (`demo`) with `HOME=/home/demo` and
`XDG_RUNTIME_DIR=/run/user/1000`. In this container everything runs as root.
