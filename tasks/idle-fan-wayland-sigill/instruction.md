The workstation fans roar and surge while nothing heavy is open, and browser
windows burn CPU at idle. Rebooting or waking from sleep resets the fan
controller back to full speed.

Start with `/var/log/`, `/app/bin/coredumpctl`, `/app/bin/hwmon-ctl`, and
`/app/bin/apply-fan-curve`. Default curve settings live in
`/etc/fan-curve.json`. Desktop and browser configurations live under
`/home/demo/.config/`.

Fix the machine so the following all hold.

- Browser flags in `/home/demo/.config/chrome-flags.conf` and
  `/home/demo/.config/chromium-flags.conf`, plus desktop settings in
  `/home/demo/.config/hypr/hyprland.lua`, keep Chromium and Electron apps on
  hardware rendering without triggering the crash loop in the logs. Both flags
  files must avoid native Wayland even when launched outside Hyprland. Keep
  existing GPU-acceleration flags (`--enable-gpu-rasterization`, and
  `--ignore-gpu-blocklist` in `chrome-flags.conf`) without switching to
  software rendering flags, and keep unrelated desktop settings in
  `hyprland.lua` intact.
- `/app/bin/apply-fan-curve` applies `/etc/fan-curve.json` when called with no
  arguments, or a given curve JSON path when passed one argument. It must work
  unprivileged via `/app/bin/hwmon-ctl` without requiring root or writable
  `/run` paths, apply any valid 5-point curve with non-decreasing temperatures
  through `/app/bin/hwmon-ctl`, leave `pwm2_enable` at `5` with the curve step
  times and tolerance configured, and exit non-zero without altering sensor
  state if a curve is invalid. Live `/var/lib/hwmon/nct6797.json` state does
  not need to be persisted directly; the verifier tests `/app/bin/apply-fan-curve`
  against fresh simulated states through `/app/bin/hwmon-ctl`.
- Configure the missing motherboard sensor driver at
  `/etc/modules-load.d/nct6775.conf` so it loads at boot.
- `/etc/systemd/system/fan-curve.service` runs `/app/bin/apply-fan-curve` at
  boot and after suspend, hibernate, and hybrid-sleep resume.
- Leave unrelated GPU fan control state untouched.
