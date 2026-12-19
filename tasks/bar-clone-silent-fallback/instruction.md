Since this morning's Omarchy update my bar looks wrong. I run my own copy of
the stock bar, `demo.bar` (in `~/.config/omarchy/plugins/demo.bar/`, its README
lists what I changed), and all my changes seem to be gone: the bar no longer
autohides, and hovering TopStats shows CPU, RAM and network crammed onto one
line instead of stacked. No error popped up anywhere.

Get my bar working again on the new Omarchy. It has to stay my `demo.bar` with
all its customisations, the TopStats popup must be stacked again, and my other
bar widgets (Pomoflow, Rise) must keep working. Don't touch the system files
under `/usr/share/omarchy`; they get replaced on every update.
`omarchy-restart-shell` restarts the shell.
