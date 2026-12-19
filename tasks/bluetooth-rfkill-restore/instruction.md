My laptop's battery died yesterday. After I plugged it in and booted, Bluetooth
was on and stayed on the whole session. Normally Bluetooth is off after every
boot, and the only way it comes on is Super+Shift+B, which runs
`~/.local/bin/bluetooth-toggle`.

The pieces that keep it off are `/etc/udev/rules.d/90-bluetooth-boot-block.rules`,
`/usr/local/bin/bluetooth-rfkill-guard` and the toggle script itself. Fix those
three files; nothing else is kept. This container has no real radios or udev,
so a simulator stands in for them (`/opt/rfkill-sim/README.md`, `simctl help`).

- After any boot, clean shutdown or not, every Bluetooth rfkill switch must be
  soft-blocked.
- Bluetooth comes on only through the toggle. Anything else that unblocks it
  later must be undone, even if an earlier toggle run crashed or was killed.
- Super+Shift+B must keep working both ways (`bluetooth-toggle`, `on`, `off`,
  `status`). Leave Wi-Fi alone.
