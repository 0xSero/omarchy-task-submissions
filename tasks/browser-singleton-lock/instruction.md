During `omarchy-migrate`, migration `1786643346.sh` (which repairs the Copy URL
extension shortcut in Chromium-family browser profiles) gets stuck in an
infinite loop asking me to close browser windows—even after every browser is
closed and the machine has rebooted. When I cancel the prompt because a browser
actually is open, the migration is mistakenly recorded as completed anyway.
Profiles with spaces in their names (such as `Profile 1`) also fail to repair.

Fix `/app/omarchy/migrations/1786643346.sh`. Only that file is collected for
checking.

Environment notes:

- `/app/bin/omarchy-migrate` runs pending scripts in `$OMARCHY_PATH/migrations/`
  and records each filename in `$HOME/.local/state/omarchy/migrations/` only
  when the script exits `0`.
- `omarchy-confirm` is a stand-in confirmation prompt. It prints the prompt to
  stderr, appends each prompt to `$MIGRATE_CONFIRM_LOG` when set (unset by
  default), and reads scripted responses (`yes`, `no`, `close:<pid>`) from
  `$MIGRATE_CONFIRM_PLAN` when set (unset by default; defaults to `yes`).
- `OMARCHY_HOSTNAME` overrides the local hostname for testing (set to
  `omarchy-workstation-01` in this container). When unset, use the system
  hostname.
- `/home/demo` starts with a broken Chromium profile (`Default` and `Profile 1`)
  that has leftover lock files from a crashed browser, plus an already-migrated
  Brave profile.

What must change:

- Stale Chromium-family lock files (`SingletonLock` pointing to a dead PID, a
  reused non-browser PID, or a zombie browser process on this host, as well as
  stale/unconnected `SingletonSocket` files) must not be treated as an open
  browser and must not trigger `omarchy-confirm`.
- `SingletonLock` targets have the Chromium Linux format `<hostname>-<pid>`,
  where `<hostname>` may itself contain hyphens. Treat locks created by a
  different host as in use (do not assume a local PID check applies across
  hosts).
- Only browsers that actually have at least one profile needing the Copy URL
  shortcut repair may block or trigger prompts. A running browser whose profiles
  do not need repair must not block migrating another browser and must not have
  its files modified.
- All profiles under each affected browser directory (including profile names
  containing spaces like `Profile 1` or `Work Profile`) must be repaired while
  preserving unrelated keys and shortcuts in `Preferences`.
- If a browser that needs repair is open and `omarchy-confirm` returns non-zero
  (user declines), exit non-zero without editing open profiles or deleting live
  lock files so `omarchy-migrate` does not record the migration as completed.

What must keep working:

- When a browser needing repair is genuinely running, keep prompting via
  `omarchy-confirm` until it closes (re-checking after each `yes`), never
  modify its `Preferences` while it is open, and never delete or alter live
  `SingletonLock`, `SingletonSocket`, or `SingletonCookie` files.
- Once the open browser closes, proceed with the repair and exit `0` so
  `omarchy-migrate` records `1786643346.sh` as completed.
- Running the migration again after repair must be a clean no-op with no prompts.
