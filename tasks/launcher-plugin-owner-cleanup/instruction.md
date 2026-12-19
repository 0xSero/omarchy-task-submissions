Removing my plugin's launcher makes that icon disappear, but its other launcher
still works and its widget stays on the Quickshell bar. I also develop plugins
through symlinks and need my checkout to survive an uninstall.

Fix **/app/lib/launcher_owner.py**. The supplied
`/app/bin/omarchy-remove-launcher-entry <desktop-id> [name]` calls this module.
Keep its three public functions usable directly. Use only the Python standard
library, the supplied environment mapping and callbacks. Treat desktop fields
as untrusted data. Never execute them or invoke real uninstall tools.

### Identify the owner

- `parse_desktop_entry(path)` returns a dict of the first value for each key
  in `[Desktop Entry]` only. Split at the first `=` and trim whitespace from
  both ends of the key and the value. For example, `  Name = A=B  ` gives
  key `"Name"` and value `"A=B"`. Preserve quotes and escapes. Ignore blank
  lines, # comments and other groups (including Desktop Actions).
- `plugin_owner_for_desktop(desktop_file, home_dir, plugins_dir)` returns
  a plugin ID or None. The caller handles XDG scope. Only regular, non-symlink
  desktop files qualify. Accept paths as strings or Path objects.
- Check the executable in `Exec=` first. If `Exec=` is absent or yields no
  owner after unwrapping, inspect `TryExec=` using exactly the same shell-style
  quoting, escaping and wrapper rules. This fallback extends the initial scope
  of PR #23774 because a launcher may delegate through a generic wrapper and
  identify the plugin executable only in `TryExec=`. Webapps and TUIs always
  take precedence and have no owner, even with a plugin `TryExec=`. Ignore
  arguments, field codes and assignment values as ownership evidence.
- Support POSIX shell word quoting and backslash escapes, including spaces.
  Unwrap `env` or `/usr/bin/env` with zero or more NAME=value words, and
  `sh -c` or `/bin/sh -c` with a single simple command string, optionally
  starting with `exec`. These wrappers can nest. Parse each command separately.
  After tokenization expand leading `~/` or `$HOME/` using home_dir, even
  inside quotes. No other expansions or shell programs are required.
  Unbalanced quotes give no executable.
- The executable must name an existing regular file via
  `<plugins_dir>/<id>/...` where plugins_dir is
  `$HOME/.config/omarchy/plugins`. Require an absolute path after expansion,
  no `..` component, and an installed directory with an ID matching
  `[A-Za-z0-9][A-Za-z0-9._-]*` containing no `..`. The resolved file must
  remain inside that ID's resolved directory. A top-level ID symlink to
  a development directory counts, but a direct path to the checkout does
  not. Exclude built-ins under `/usr/share/omarchy/shell/plugins`, even
  through links. Missing paths and link loops have no owner.

### Remove the selection

`remove_launcher_entry(desktop_id, entry_name, env, confirm_fn, handlers)`
returns 0 on success and a nonzero integer on failure or cancellation.

1. Reject empty IDs, `.`, `..`, `.desktop`, leading dashes, slashes and
   newlines. Append `.desktop` if absent. Pick the first matching file in
   the applications subdirectory of XDG_DATA_HOME (default
   `$HOME/.local/share`), then each nonempty colon-separated XDG_DATA_DIRS
   root (default `/usr/local/share:/usr/share`). Empty settings use defaults.
   Fail without side effects for missing or invalid IDs.
2. Route by the unwrapped Exec command first. `omarchy-launch-webapp` and
   `omarchy-webapp-handler` call the webapp handler. `$TERMINAL` and
   `xdg-terminal-exec` with an exact `-e` argument call the tui handler.
   Match executable basenames. Both handlers take the desktop ID without
   its suffix. Leave files alone.
3. For any remaining system entry call pacman with the full desktop path.
   If false, call flatpak with the suffix-free ID. Fail if neither claims
   it. Never modify system entries or remove plugins for them.
4. For an ordinary user entry unlink just that launcher, without prompting.
   For an owned user entry first call `confirm_fn(plugin_id, entry_name)`
   once (use the suffix-free ID for an empty name). A refusal must leave
   everything untouched and call no handlers.
5. On approval remove every exact match from `$HOME/.config/omarchy/shell.json`.
   In this model `enabledPlugins` lists IDs, `plugins` is a list of records
   or a map keyed by ID, and each `bar.layout` slot lists widgets. Records
   and widgets can be ID strings or objects with an `id` key. Preserve
   array order and all other data, including nested settings. Fields or
   the whole file may be absent. Do not create missing ones. Assume valid JSON.
   Remove the installed directory tree or unlink only its top-level symlink.
   Delete all and only this owner's user launchers (direct `*.desktop`
   children, including the selection). Call shell-plugin-remove once with
   the plugin ID.
6. After either kind of user deletion call update-desktop-database once
   with the user applications directory.

`handlers` maps the names above to one-argument callbacks taking strings.
They only report operations and return lookup results. Your module must
perform the file changes. The CLI logs calls as JSON arrays, reads y/yes
from stdin for approval, and simulates package ownership with
`PACMAN_OWNED=1` and `FLATPAK_INSTALLED=1`.
