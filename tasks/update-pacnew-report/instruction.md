Omarchy shipped a fix in `/etc/mkinitcpio.conf.d/omarchy_hooks.conf`, a config file from one of its own packages, and it never took effect on my machine. I had edited that file once, so when `omarchy update` upgraded the package, pacman kept my copy and saved Omarchy's new version beside it as `omarchy_hooks.conf.pacnew`. The only notice was a single `warning:` line in the middle of the upgrade output. I found it weeks later.

Change `omarchy update` (`/app/bin/omarchy-update`) so that every update, for as long as such files are waiting, lists the config updates from Omarchy's own packages (the packages that come from the `omarchy` repository) that pacman left as `.pacnew` files, before the update offers a reboot. The messages are in the catalog `/app/default/i18n/en/cli.json` and are printed through `omarchy-i18n`, like the script's other messages: `update.pacnewHeading`, then the full path of each such `.pacnew` file on a line of its own, then `update.pacnewKept`, then `update.pacnewMerge` with `%1` replaced by `DIFFPROG="nvim -d" pacdiff -s`. Each appears once per update.

Everything else must keep working:

- Nothing is printed when no Omarchy package has a `.pacnew` waiting. Other packages' `.pacnew` files, and `.pacsave` and `.pacorig` files, are ordinary Arch upkeep: leave them out.
- This is a report. It never merges, moves, changes or removes a file.
- If `pacdiff` fails, print `update.pacnewLookFailed` and let the update carry on. On a machine without the `omarchy` repository there is nothing to report.
- The update keeps its exit statuses, its failure messages and its reboot offer.

Every other command in `/app/bin` is a stand-in that logs its calls. `pacman` and `pacdiff` answer from a package database of their own. The header of `/app/bin/omarchy-stand-in` lists the queries they answer and how to set up a scenario, for example `UPGRADE_WRITES=/etc/mkinitcpio.conf.d/omarchy_hooks.conf.pacnew bash /app/bin/omarchy-update -y` after creating the edited config files it lists. Only `/app/bin/omarchy-update` is graded, together with `/app/bin/omarchy-update-pacnew` if you put part of the change in a new command by that name.
