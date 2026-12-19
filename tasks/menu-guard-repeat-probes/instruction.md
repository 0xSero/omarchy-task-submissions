The Omarchy menu decides which rows to show, tick or grey out by running every row's `when:`, `checked:` and `disabled:` guard, each a bash condition, in one batch script that `guardScript` in `/app/shell/plugins/menu/MenuModel.js` writes. The menu opens on the previous batch's answers, so however long a batch takes is how long a row can be out of date. Each batch starts about a hundred processes, and many of them repeat: on the shipped menu, one batch on an x86 laptop starts `omarchy-hw-x86` ten times and `omarchy-hw-laptop` six times, for the same answer every time.

Change `guardScript` so that the guards that run the same command first start it once per batch between them. A guard runs a command first when it begins with it, after at most a `!`, and the command is followed by `&&`, `||` or the end of the guard; this concerns `omarchy-` commands whose arguments are plain words (letters, digits and `._-+=:,/`), with no quotes, expansions or redirections, in guards that do not read `$?`. Two guards run the same command when its name and arguments are the same. Where a guard runs a command anywhere else, for example in braces, a pipe or another shell, that run may stay as it is.

Everything else must keep working:

- Every guard answers exactly as it does today, whatever the commands print or exit with, and the batch exits with the same status.
- No command starts more often than it does today, and no command starts that no guard would have started today: in `omarchy-hw-laptop && omarchy-hw-internal-monitor`, a desktop never asks about an internal monitor.
- The helpers the batch already answers inside bash (`omarchy-pkg-present`, `omarchy-pkg-missing`, `omarchy-cmd-present`, `omarchy-cmd-missing`) and the readers listed in `GUARD_READERS` work as today.
- A menu with no guards still gets an empty script, and the shell keeps the model loaded and calls `guardScript` again whenever the menu refreshes, with whatever rows it has then.

The menu runs the script with bash. In `/app/bin`, `omarchy-stand-in` stands in for the commands guards run and logs every start; its header explains how to set their answers and count the starts. Only `/app/shell/plugins/menu/MenuModel.js` is graded, on a menu you have not seen.
