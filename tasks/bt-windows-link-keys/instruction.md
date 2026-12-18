My laptop dual-boots Windows and Omarchy. My headphones and earbuds are paired
in both systems, but they only work in the system I paired them in last. In
Omarchy they fail with `Permission denied (13)`. Re-pairing every time I switch
is not an option. I paired everything in Windows last.

I exported the Windows `SYSTEM` registry hive with chntpw's `reged -x` to
`/root/windows/SYSTEM.reg`. BlueZ keeps its pairings in `/var/lib/bluetooth`.

Write `/usr/local/bin/bt-sync-windows-keys` (runs as root):

- `bt-sync-windows-keys [REG_FILE]`, where `REG_FILE` defaults to
  `/root/windows/SYSTEM.reg`.
- Devices paired in both systems must end up using the key Windows uses, so
  they work in both.
- Leave everything else in BlueZ as it is: devices paired on only one side,
  Bluetooth LE devices, and all other pairing data.
- If it changed something, restart bluetooth with
  `systemctl restart bluetooth` so BlueZ reloads the keys. Do not restart it
  when nothing changed, because that drops my connected devices.
- I will run it again after future pairings in Windows, with new exports.

Then run it once for the current export.
