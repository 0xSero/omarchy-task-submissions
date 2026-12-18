I run `/usr/local/bin/idle-power-profile` as a user service. It switches
Omarchy's idle timeouts in `~/.config/omarchy/shell.json` by power source:
on AC the screensaver starts after 15 minutes and the screen locks after 20,
on battery after 5 and 10 minutes.

Since I set it up, the screensaver and the lock sometimes stop working
altogether. After I plug in or unplug the charger they never come on again
until I log out and back in.

Fix it so that after any power change the screensaver and lock come on at the
timeouts for the current power source. Also:

- Stay Awake (`omarchy-shell idle stay-awake on`) must keep working: while it
  is on nothing starts, and a power change must not turn it off.
- If the screen is locked when I plug in or unplug, it must stay locked.
- Keep the rest of `shell.json` as it is.

The shell in `/usr` is Omarchy's, so don't change it. Fix this on my side
(`/usr/local` and `~/.config`).

This container simulates my session. Run `session` to see how to start it,
plug and unplug the charger, and pretend I was idle. The grader starts a fresh
session with your `/usr/local` and `~/.config`, then plugs and unplugs the
charger and checks the screensaver, the lock and Stay Awake.
