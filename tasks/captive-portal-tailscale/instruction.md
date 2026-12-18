Signing into a Wi-Fi captive portal is broken when a Tailscale exit node is
active, on non-English locales, when the user clicks "Sign into network" twice,
or when the browser launcher fails. Separately, migration `1792507034.sh`
silently succeeds even when `nmcli general reload conf` fails, leaving
NetworkManager on its old connectivity endpoint.

Fix both files (both are collected for checking):

- `/app/omarchy/bin/omarchy-network-captive-portal`
- `/app/omarchy/migrations/1792507034.sh`

Environment notes:

- `omarchy-network-captive-portal <url>` runs in an offline container with
  stand-ins under `/usr/local/bin/` for `tailscale`, `nmcli`, `hyprctl`,
  `omarchy-launch-webapp`, `omarchy-notification-send`, `omarchy-i18n`,
  `omarchy-cmd-present`, `systemctl`, and `sudo`.
- Tailscale's local API UNIX socket is at `/var/run/tailscale/tailscaled.sock`
  and accepts `POST http://local-tailscaled.sock/localapi/v0/set-use-exit-node-enabled?enabled=false`
  and `?enabled=true` (via `curl --unix-socket`).
- `nmcli networking connectivity check` returns localized text unless invoked
  with `LC_ALL=C` (where it returns `portal` or `full`).

What must change in `/app/omarchy/bin/omarchy-network-captive-portal`:

- Serialize ownership with a non-blocking `flock` on
  `${XDG_RUNTIME_DIR:-/run/user/$UID}/omarchy-network-captive-portal.lock`
  (closing the lock FD for backgrounded children so they do not keep the lock
  held). If another instance already holds the lock, only re-open the portal
  window (`omarchy-launch-webapp "$url"`) and exit `0` without touching
  Tailscale.
- When holding the lock:
  - If `tailscale` is present and `tailscale status --json` shows an active
    exit node (`.ExitNodeStatus != null`), pause it via `POST
    /localapi/v0/set-use-exit-node-enabled?enabled=false` **before** opening
    the portal window, and send a notification (`omarchy-notification-send`).
  - If no exit node is active, do not call `set-use-exit-node-enabled`.
  - Launch `omarchy-launch-webapp "$url"` in the background and poll
    `LC_ALL=C nmcli networking connectivity check` until it returns `full`.
  - If the launcher exits non-zero before connectivity becomes `full`, stop
    waiting and exit non-zero (do not hang).
  - Once connectivity is `full`, close the portal window via `hyprctl` (match
    `hyprctl clients -j` for class `^chrome-<host-dots-escaped>__.*$` and
    dispatch `hl.dsp.window.close({ window = "class:..." })`).
  - Always restore a paused exit node (`enabled=true`) on exit—including on
    normal completion, launcher failure, or `SIGINT`/`SIGTERM`—and send a
    normal notification on restore or a `-u critical` notification if restoring
    fails.

What must change in `/app/omarchy/migrations/1792507034.sh`:

- Only reload NetworkManager (`nmcli general reload conf`) when
  `systemctl is-active --quiet NetworkManager` succeeds.
- If `nmcli general reload conf` fails while NetworkManager is active, exit
  non-zero so the migration stays pending.
