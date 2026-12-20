A closed laptop on AC suspends when a tiled dock briefly drops its driven output, even with stay-awake on. After waking it sometimes sleeps again 30 seconds later. An upgrade can also report success without changing the running policy.

Repair `/app/upgrade.py` and `/app/policy.py` only. This is a synthetic offline model: use Python's standard library, the supplied `Path` root and the fixed `machine.py` API. Never touch the host or run services. `machine.seed(root)` creates a sample pre-upgrade tree.

## Configuration

- `stage(root)` installs or replaces just `usr/lib/systemd/logind.conf.d/30-lid-power.conf`. The package sets only the external-power action to `ignore`. It must work on an empty tree too.
- `resolve(root)` returns the effective actions as a dict with keys `battery`, `ac`, `docked`. These correspond to `HandleLidSwitch` (default `suspend`), `HandleLidSwitchExternalPower` (default inherits the final battery action), and `HandleLidSwitchDocked` (default `ignore`).
- Read optional `etc/systemd/logind.conf` first. For `systemd/logind.conf.d/*.conf` under `usr/lib`, `run`, `etc`, a higher layer (listed low to high) replaces the entire lower file with the same basename, even with an empty file. Apply surviving files in overall lexical basename order.
- In `[Login]` only, last valid assignment wins. Trim whitespace. Ignore blank lines, whole-line `#` or `;` comments, unknown keys and invalid values. Actions are `ignore`, `suspend`, `hibernate`; an empty assignment restores that key's default. Files are plain UTF-8, without quoting or continuations.

## Upgrade

`migrate(root, manager)` never writes configuration. Packaging can lag: return `75` without contacting the manager until the vendor file itself exists. Otherwise return `0`. If the full live policy already matches disk, do nothing. Otherwise attempt one reload, never a restart. Request reboot with reason `lid-policy` if reload fails or the post-reload read does not confirm the full effective policy. Preserve existing reboot reasons. Use only `read()`, `reload()` and `request_reboot(reason)`.

## Lid replay

`replay(settings, samples)` returns ordered `(time, action)` pairs without modifying inputs. Samples are full snapshots in increasing seconds, starting awake with lid previously open. Each port is `(kind, connected, enabled)`; `DP` and `HDMI` are external, `eDP` is internal.

- On an open-to-closed edge with no connected external port, emit `lock` first. A wake supplies the current lid position, not a close edge.
- At every awake closed sample, use `docked` if any external port is both connected and enabled; otherwise use `ac` on power or `battery` off power. Stay-awake only affects idle, not lid handling.
- `ignore` emits nothing. Either sleep action suppresses subsequent samples until a wake. Each wake (including an initial wake) suppresses sleep, not locking, for 30 seconds. Re-evaluate on samples only, including exactly at the deadline. No synthetic timer events.
