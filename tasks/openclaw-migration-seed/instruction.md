Migration `1790397381.sh` (moving packaged OpenClaw to a self-updating copy
under `~/.openclaw`) shipped before the seed package files
(`/usr/share/openclaw/install-cli.sh` and `/usr/share/openclaw/openclaw.tgz`)
were available. Whenever those seed files are missing on a machine with the
`openclaw` package installed, `1790397381.sh` exits `1` and stops
`omarchy-migrate` from running every migration after it.

Fix all three files (all three are collected for checking):

- `/app/omarchy/bin/omarchy-migrate`
- `/app/omarchy/migrations/1790397381.sh`
- `/app/omarchy/migrations/1792334754.sh`

Environment notes:

- `/app/omarchy/bin/omarchy-migrate` is the stock Omarchy migration runner.
  It uses `OMARCHY_PATH`, `OMARCHY_MIGRATION_STATE` (default
  `$HOME/.local/state/omarchy/migrations`), and for package-database tracking
  should support `OMARCHY_PACKAGE_DB` (default `/var/lib/pacman/local`).
- `omarchy-pkg-present`, `omarchy-install-openclaw-cli`, and
  `omarchy-notification-dismiss` are offline stand-ins under `/usr/local/bin/`.

What must change in `/app/omarchy/bin/omarchy-migrate`:

- Support **deferred migrations** using exit code `75` (`EX_TEMPFAIL`) paired
  with a non-empty note written to `$OMARCHY_MIGRATION_DEFER` (a temp file path
  passed to each migration):
  - When a migration exits `75` **and** wrote a non-empty note to
    `$OMARCHY_MIGRATION_DEFER`: do **not** mark it done, record the current
    package-database stamp (a deterministic hash of the sorted package
    subdirectories under `${OMARCHY_PACKAGE_DB:-/var/lib/pacman/local}` in
    `LC_ALL=C`), continue running later migrations in the queue, and exit `0`
    overall (if no later migration fails).
  - A bare `exit 75` with an empty `$OMARCHY_MIGRATION_DEFER` must be treated
    as an ordinary failure (stop the queue and exit `75`).
  - `omarchy-migrate --pending` (and `--check`) must omit deferred migrations
    while the package-database stamp still matches the stamp recorded at
    deferral, and must report them pending again as soon as the package
    database changes (or if the package database cannot be read).
  - If a later migration in the same `omarchy-migrate` run modifies the package
    database after an earlier migration deferred, re-run that deferred
    migration once at the end of the run.
  - Support `omarchy-migrate --rearm <migration.sh>` (validating that the
    argument matches `^[[:alnum:]_.-]+\.sh$` and rejecting unsafe paths):
    remove the done marker for `<migration.sh>` and record the current
    package-database stamp as deferred so it waits until packages change.

What must change in the migrations:

- `/app/omarchy/migrations/1790397381.sh`: retire it so it exits `0` without
  changing anything (allowing upgrades past it).
- `/app/omarchy/migrations/1792334754.sh`:
  - Exit `0` without doing anything if `omarchy-pkg-present openclaw` fails.
  - If `/usr/share/openclaw/install-cli.sh` or `/usr/share/openclaw/openclaw.tgz`
    is not readable, write a non-empty waiting reason to
    `${OMARCHY_MIGRATION_DEFER:-/dev/null}` and `exit 75`.
  - Once both seed files are readable, run `omarchy-install-openclaw-cli --now`.

What must keep working:

- Ordinary migration failures (non-zero exit codes other than noted `75`) still
  stop the queue, leave the migration unmarked, and propagate the exit status.
- Already-completed migrations are skipped on subsequent runs.
