The headless automation browser on my Omarchy machines is unusable, and it looks
like more than one thing is wrong.

It runs from a systemd user unit that calls
`/app/bin/omarchy-headless-browser <profile> [cdp-port]`. The script starts a
private Xvfb display and runs Chromium on it.

- On the machine with an NVIDIA card the unit crash-loops. Xvfb dies with status
  139 before Chromium starts. A machine without NVIDIA drivers gets past this.
- Where it does start, pages render in a tiny viewport. The virtual screen is
  1920x1080, but my `existing` profile gets about 620x253. A new profile is also
  too small, though not by as much. My desktop is Hyprland at 2x HiDPI scaling, and
  the systemd user environment carries its desktop and scaling variables (see
  `/app/etc/user-session.env`). Starting the script from a bare SSH shell helps,
  but `existing` still doesn't fill the screen.

Please fix `/app/bin/omarchy-headless-browser`. It is the only file I deploy, so
the fix has to live there and work with any profile and on hosts you can't see.

What I need:

- The browser window fills the virtual screen and pages get that full size as
  their CSS viewport. `SCREEN_WIDTH` and `SCREEN_HEIGHT` still choose the screen
  size.
- It works with and without the NVIDIA driver files, for new and existing profiles.

What already works and has to stay that way:

- Chromium uses `/app/state/profiles/<profile>` and serves CDP on 127.0.0.1 at
  the requested port, or 9222 when none is given. Saved files in a profile are
  mine. The launcher must not edit, reset or move them.
- The browser stays on its own Xvfb display, and the desktop's `WAYLAND_DISPLAY` and
  `OZONE_PLATFORM` stay out of its environment.
- When the browser exits, or the script gets SIGTERM, its Xvfb goes away too.
- `/app/bin/omarchy-desktop-browser` opens on my Wayland desktop at 2x. Leave it
  and the driver files in `/app/etc/glvnd` (linked from `/etc/glvnd`) alone.

This container has no GPU or desktop. `Xvfb` and `chromium` are stand-ins that
behave like the real ones for this problem. Chromium stays open for a second and
writes the size it got to `launch-report.json` in the profile directory.
`/app/etc/user-session.env` is a copy of the systemd user environment, so this
reproduces the unit:

```sh
env $(cat /app/etc/user-session.env) /app/bin/omarchy-headless-browser existing 9222
```
