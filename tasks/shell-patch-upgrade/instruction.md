This machine keeps local touch changes on top of the `omarchy` package, and two
pacman hooks reapply them after every install or upgrade.
`/app/bin/omarchy-touch-patches` applies a patch series and
`/app/bin/omarchy-touch-tweaks` makes small text replacements. They have caused
trouble ever since a patch and a tweak started to share a file:

- The menu's back button is missing, and the patches command says `Menu.qml` isn't
  the package's file, every time it runs.
- After an upgrade, half of a patch was in the shell and the other half wasn't. It
  was never mentioned again.
- Reinstalling one file brought it back without its changes.
- A full disk left an empty file, and the shell didn't start.

Repair the two commands so that the touch changes can be relied on:

- Once both have run, in either order, every file is what the installed package
  ships, plus each patch that fits in name order, plus each tweak that then fits in
  name order, and nothing else. That holds whatever happened before: upgrades,
  downgrades, single files reinstalled, failed runs, and patches or tweaks that were
  added, changed or removed.
- A patch or tweak goes in completely or not at all. While one is left out, at least
  one of the commands names it and exits non-zero on every run. Otherwise both
  exit 0.
- The owner sometimes edits these files by hand. If a file that a patch or tweak
  targets, or that the commands wrote, holds someone else's change, neither command
  touches anything under `usr`, and at least one names the file and exits non-zero.
  Reinstalling that file clears the problem.
- The running shell reloads every file that is written, so running the commands again
  with nothing to do writes nothing under `usr`.
- A run that fails exits non-zero and never leaves a damaged file.

Only the two commands are collected, so keep helpers inside them. The hooks, the
configuration and the package database stay as they are.

Both commands take the system root from `TOUCH_ROOT` (default `/`):

- `etc/omarchy-touch/patches/*.patch` change or create files under
  `usr/share/omarchy`, with `patch -p1 --fuzz=0`.
- `etc/omarchy-touch/tweaks/*.json` hold a `file` under `usr/share/omarchy` and its
  `edits`. A `find` is literal text that must occur exactly `count` times when its
  edit is reached. All of them are replaced.
- `var/lib/pacman/local/omarchy-<version>/mtree` is pacman's record of the package's
  files.
- `var/lib/omarchy-touch` is for the commands' own use and starts empty.

`demo-pacman ROOT VERSION` installs or upgrades a demo package (`4.6.0-1` or
`4.6.1-1`) in a scratch root and runs the hooks as pacman does, for example
`demo-pacman /tmp/root 4.6.0-1`. The system is offline, with Python 3.12, bash and
GNU patch.
