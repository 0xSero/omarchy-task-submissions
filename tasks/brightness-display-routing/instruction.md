Omarchy's display brightness helpers in `/app/bin/omarchy-brightness-display`
and `/app/bin/omarchy-brightness-display-ddc` misroute external monitors and
mishandle DDC/CI caching and VCP scaling:

1. Focusing an external monitor that does not support DDC/CI (or is excluded by
   the platform `displays.conf` guard) falls through to `brightnessctl` and
   silently dims the laptop's internal panel instead of failing.
2. Passing `--monitor <name>` (with or without `--no-osd`, in either order) is
   ignored or drops `--no-osd`. External Apple displays must route to
   `omarchy-brightness-display-apple`, internal panels (`eDP-*`, `LVDS-*`,
   `DSI-*`) must route to `brightnessctl`, and other external monitors must
   route to DDC/CI.
3. Connector-to-I2C bus detection in `omarchy-brightness-display-ddc` matches
   connector prefixes loosely (`DP-1` can match `card0-DP-10`).
4. DDC caching fails in both directions:
   - Missing or never-responding external displays are not negatively cached
     (`unavailable <epoch>`, 60-second TTL), causing repeated slow `ddcutil
     detect` scans on every poll.
   - A previously working bus that later fails `getvcp` or `setvcp` (for
     example after reconnecting a monitor onto a new I2C bus) either keeps the
     stale bus cached or marks it `unavailable` for 60 seconds instead of
     invalidating the cache so the next call re-detects immediately.
   - Absolute percentage writes (`50%`) still issue a redundant `getvcp 10`
     even when a fresh range cache (`<bus> <max> <epoch>`, 10-second TTL) is
     available.
5. Monitors whose VCP feature `10` maximum is not `100` (such as `60` or `255`)
   get wrong percentages and raw targets, and relative `5%` adjustments around
   `<= 5%` fail to step by `1%` or clamp within `1..100`.

Fix `/app/bin/omarchy-brightness-display` and
`/app/bin/omarchy-brightness-display-ddc`.

CLI and environment contract:

- `/app/bin/omarchy-brightness-display [--no-osd] [--monitor <name>] [+N%|N%-|N%]`
  - Without a step argument, print the current integer brightness percentage
    (`0`–`100`) and exit `0` (or exit non-zero if unavailable).
  - With a step argument, adjust brightness and invoke
    `omarchy-osd -i brightness -p <percent>` unless `--no-osd` is set (for Apple
    displays, forward `--no-osd` to `omarchy-brightness-display-apple`).
  - Resolve `<name>` from `--monitor`, otherwise `omarchy-hyprland-monitor-focused`.
  - Honor `DISPLAYS_CONF` (default `/usr/share/omarchy-platform/displays.conf`)
    and `DRM_ROOT` (default `/sys/class/drm`): if `$DISPLAYS_CONF` contains a
    bare `ddc-require-connector-ddc` directive, only probe DDC when
    `$DRM_ROOT/card*-<monitor>/ddc` exists; otherwise fail (`exit 1`) without
    touching `brightnessctl`.
- `/app/bin/omarchy-brightness-display-ddc <monitor> [+N%|N%-|N%]`
  - Cache files live under
    `${XDG_RUNTIME_DIR:-/tmp}/omarchy-brightness-display-ddc/<monitor>.bus`.
  - Use `ddcutil --skip-ddc-checks detect --brief`,
    `ddcutil --bus <bus> --skip-ddc-checks getvcp 10 --brief`, and
    `ddcutil --bus <bus> --skip-ddc-checks --noverify setvcp 10 <raw>`.
  - Scale percentages with half-up rounding:
    `percent = (current * 100 + maximum / 2) / maximum` and
    `raw_target = (target * maximum + 50) / 100`.
  - Step `+5%` by `+1%` when `percent < 5`; step `5%-` by `-1%` when
    `percent <= 5`; clamp written targets to `1..100` and print the new integer
    target percentage on stdout.
  - Keep healthy internal-panel `brightnessctl`, Apple display, and DDC flows
    working cleanly.
