When I log in to Omarchy with my laptop docked, I get a toast saying
"Cannot disable the only detected display", sometimes twice. The laptop panel
then stays on, even though the external monitor comes up a moment later.
Running the same script by hand after that works fine.

Please fix my Hyprland config in `/app/config/hypr`:

- `scripts/disable-internal-on-external.sh`
- `autostart.conf`
- `autostart.lua` (I'm partway through moving from `.conf` to Lua, and both
  files are loaded at login)

What I want on every login, not just the first one after a boot:

- **Docked:** the laptop panel is switched off exactly once, with no toast,
  whether the external monitor is ready immediately or takes a few seconds. If
  it is going to come up at all, it does so within 5 seconds of login. It isn't
  always on the same port.
- **Not docked:** the panel stays on, with no toast and no waiting around:
  everything started at login is done in under half a second.
- **Cable plugged in, but the external monitor never becomes usable:** it may
  stay disabled, or Hyprland may only offer its `FALLBACK` placeholder. Never
  try to switch the panel off. Give up without a toast within 10 seconds.
- My other autostart programs still start exactly once each.

Only change those three files. Keep all three files in place; do not delete or
rename them. Autostart entries are written one per line as
`exec-once = command` in `autostart.conf` and `exec_once("command")` in
`autostart.lua`. They run as my regular user, not root, and `$HOME` and
`$XDG_RUNTIME_DIR` are the same directories from one login to the next, so
anything left there is still there at the next login.

You can replay a login offline with `/app/bin/run-login-autostart.py`, which
uses the docked setup in `/app/sim/docked` by default. Pass `/app/sim/undocked`,
or a directory of your own with the same layout, to try another one. `hyprctl`
and the `omarchy-*` helpers here are small stand-ins for the real commands.
`hyprctl monitors` reflects the real time elapsed since the login started, so
asking more often does not make a monitor appear sooner. Bash and Python 3 are
installed; `jq` is not.
