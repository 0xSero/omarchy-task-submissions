Our Omarchy machines with no monitor attached run hot all day. On those hosts
`omarchy-browser-prewarm.service` keeps a hidden Wayland Chromium open against a
Hyprland session that has no outputs, and the two burn about one full CPU core
between them. Running `omarchy-converge-services.sh` does not fix it, and the
load is still there after `omarchy-session.target` is started again.

Fix `/app/bin/omarchy-converge-services.sh`. It is the only file you should
change, and it runs on every host, with or without a display.

**On a host with no connected display**

- After convergence the prewarm service is stopped, and nothing can start it
  again, including `omarchy-session.target`.
- `automation-browser-xvfb.service` is a separate Chromium that needs no
  monitor. It must keep running without being restarted.

**On a host with a connected display**

- The prewarm service ends up enabled and active, whatever state the host was
  in before. Some of these machines ran without a monitor earlier.
- If it was already running, do not restart it.

**On every host**

- `omarchy-bar.service` and `automation-browser-xvfb.service` stay enabled and
  active, as they are today, without being restarted.
- The script exits 0, and a second run changes nothing.

A display counts as connected when a `card*-*/status` file in the host's DRM
directory reads `connected`. Some hosts list only unplugged connectors, and
others have no connectors or no DRM directory at all.

Keep the script's interface: the host tree comes from its first argument or
`HOST_ROOT`, and `SYSTEMD_STATE_DIR` and `DRM_DIR` can override the two
directories inside it.

There are two sample hosts in `/app/hosts`, `headless-node` and
`desktop-workstation`. This box has no real systemd or GPU, so `systemctl --user`
is a stand-in that keeps each host's state in `$SYSTEMD_STATE_DIR/units.json`.
Change that state only through `systemctl`. To see the problem:

```sh
export SYSTEMD_STATE_DIR=/app/hosts/headless-node/systemd
export DRM_DIR=/app/hosts/headless-node/sys/class/drm
systemctl --user list-units
omarchy-cpu-probe
```
