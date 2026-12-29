# Files opens in the wrong tmux project

I press Super+E in my book cover project and sometimes get my personal drafts. If I switch windows quickly, Files follows me to Notes instead. Super+Return has the same problem. A second tmux server makes it happen even without switching windows.

Run `python /app/demo.py`. Fix `/app/folder.py` and `/app/ticket.py` in this offline model of the Omarchy shortcuts. Keep the public calls `ticket.capture(frame, request)` and `ticket.dispatch(ticket, now)`. Use only the Python standard library. The snapshots stand in for the desktop and filesystem. Do not inspect the host or run the returned commands.

## Where I pressed the key

* The request's optional `pid` picks a window. Otherwise use `frame["focus"]`. Both are string keys in `frame["windows"]`. A missing window or an unrelated app gives no folder. Folio (`app == "folio"`) offers its `cwd`.
* A `terminal` offers its outer shell's `cwd`. Prefer its active tmux pane's `path` when you can identify it. The matching client must have both the terminal's `tty` and its foreground process ID (`client.pid == window.foreground`). A client on the same tty can be stale.
* Match the client's `socket` and `session` to the panes. Both `window_active` and `pane_active` must be 1. Use a pane only with exactly one matching client and exactly one selected pane, and only if that pane is alive (`dead == 0`). A torn snapshot can have missing or conflicting rows. Never guess by order or pick a different pane.
* An explicit nonempty `dir` in the request takes priority over the pane, then the outer folder. Keep these fallbacks even if the override looks valid. Only nonempty absolute Linux paths in the keypress frame's `directories` are candidates. Folder names are literal, including whitespace.

## When the app opens

Tickets can be delivered out of order in a fresh process after JSON serialization. Their internal format is yours. Do not mutate either input. Use the first captured candidate still in `now["directories"]`, or `now["home"]` if none survive. A directory that appeared only after the keypress must not win. Other state in `now`, including focus, sessions and reused window IDs, must not redirect the launch.

Return an argument list. For `kind == "files"` return `["omarchy-launch-app", "--", "folio", folder]`. For `kind == "terminal"` return `["xdg-terminal-exec", "--dir=" + folder, *args]`. Forward the optional `args` list unchanged. It is already split, and the child command can have its own flags, including `--dir=`. The default is an empty list.
