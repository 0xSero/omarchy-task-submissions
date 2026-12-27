# My workspaces changed after I switched themes

I tried two themes, picked scrolling for my editor and went back to a
theme without a layout. My editor lost its layout and a temporary setting
from a busy workspace stuck around. Once, after the saved copy went
missing, clearing the theme even deleted my current workspace files.

Repair **/app/layouts.py** using the Python standard library. Run
`python desktop.py` in /app for a small reproduction. The supplied
`desktop` module models Omarchy's layout commands on real files. Each
call below starts fresh. Only the files persist.

## Two locations

* `home` and `state` are Path objects for HOME and the resolved
  XDG_STATE_HOME. Live files go in `state / "omarchy/workspace-layouts"`.
  A missing live directory means an empty layout. See `desktop.py` for
  the exact file format and helpers.
* The theme always uses `home / ".local/state/omarchy"` as its base,
  even with custom XDG state. Under that base, read
  `current/theme/unpacked/layout`. Missing or blank means no override.
  Strip surrounding whitespace and translate the theme name `tiling` to
  `dwindle`. All other modes are canonical (dwindle, floating, scrolling).
* While an override is active, `theme-layout/applied` stores its canonical
  name as a line, and `theme-layout/own` is a full copy of the user's
  layout directory. These are the only entries in `theme-layout`.
  The saved directory can disappear between calls.

## theme(home, state, occupied)

1. Compare the request with the last applied override (missing marker
   means none). If equal, do nothing, even if the user has changed the
   live default since the last call.
2. On entering an override, save the whole live directory first, even if
   empty. On a change or removal of an existing override, replace the
   saved copy with the current live directory **only** if its effective
   default now differs from the applied name. That means the user chose
   their own default. Otherwise retain the original copy across themes,
   even if it is now missing.
3. For a new override, call `desktop.apply(live, mode, occupied)` once
   and update the marker. This helper drops empty workspace overrides
   and can create temporary ones for busy workspaces. Never copy those
   changes back just because another theme was selected.
4. On removal, restore exactly the saved directory if present. An empty
   copy clears all live files. If the copy is missing, leave the live
   directory untouched. In either case remove `theme-layout` entirely.

## choose(home, state, workspace, mode)

An explicit user choice updates that numbered file in live and also in
the saved copy if it exists. Choosing the current **live** default removes
the numbered file from both, so the workspace follows future defaults.
Use `desktop.set_slot` or write the same bytes. Do not create a missing
backup here. Choices are explicit even when a busy workspace already
shows the requested layout.

Workspace numbers are positive integers and `occupied` is a set of them.
User choices are canonical. Preserve unrelated files and the exact bytes
of saved files, including comments and subdirectories. Write only in live
and theme-layout, creating parents as needed. Inputs use ordinary files
and directories on one filesystem. No concurrent operations or I/O errors
need handling. Return values are ignored.
