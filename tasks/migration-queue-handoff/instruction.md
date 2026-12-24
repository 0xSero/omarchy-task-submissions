My Omarchy update printed a migration filename as my theme choice. On the
next login it looked frozen while waiting for me to close a browser. Once
I got past that, Copy URL broke again as soon as the browser exited.

Run `/app/demo` for a noninteractive replay. Fix the two Bash files below.
Only these files transfer to the verifier. Call the supplied commands by
name via `PATH`. The package, home directory and migration state may all have spaces.

### `/app/bin/omarchy-migrate`

* Run the visible `*.sh` files under `$OMARCHY_PATH/migrations` in C filename
  order. A regular file of the same name in the state directory means done.
  Keep the existing state override and default. Filenames fit on one line.
  Keep `--pending` and `--check` read-only. Print pending basenames one per
  line and return 0 if any, otherwise print nothing and return 1.
* Each step runs in a fresh strict Bash (`-euo pipefail`). Preserve the
  caller's input, output and error streams, including when piped. A step
  must never inherit a readable queue. Record each success before the next
  step. Stop at the first nonzero exit without marking that step.
* A step exiting 75 is waiting for a package. Log its filename and a
  form of `defer`, `wait` or `retry` on one line. Return 0 to the updater.
  Resume on the next run. Propagate any other failure code. Only a drained
  run (including an empty queue) calls
  `omarchy-notification-dismiss "Omarchy Migrations"` once, best effort.

### `/app/migrations/1786643346.sh`

The three browser roots are in the script. A root needs attention if any
immediate, visible profile has stale `Preferences` or a previous repair
backup. A backup counts even while `Preferences` is missing. A running
browser can write the old settings back on exit. Keep backups. A root is
open if `SingletonLock` exists (even a dangling symlink) or `SingletonSocket`
is a Unix socket.

* Before writing anything, while any affected root is open, ask the user
  to close it with the supplied `gum confirm "..."`. The prompt must be
  visible on the terminal. Decline or no terminal means exit 1. A yes
  only means check again. Browser exit can change any profile. Ignore
  unrelated open browsers.
* Use the supplied `copy-url-prefs needs "$pref"` (0 for a stale binding,
  1 otherwise) and `copy-url-prefs repair "$pref"` for the actual edits.
  Repair only currently stale files, once each. The helper saves the first
  original as `Preferences.omarchy-copy-url-repair.bak`. Inputs are valid.
* After the batch, **verify**. If an affected browser has reopened or a
  stale binding has returned, exit 1 and leave the retry to the next run.
  Do not prompt or write again in that pass. A closed, clean profile with
  just a backup needs no further edits.
