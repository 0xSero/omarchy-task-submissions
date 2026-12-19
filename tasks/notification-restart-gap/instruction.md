While the Omarchy shell is restarting, `org.freedesktop.Notifications` briefly has no D-Bus owner. `omarchy-notification-send` fails immediately with errors such as `Call failed: The name is not activatable`, so update and invitation notifications sent during a restart are lost even though the new shell is about to take over. Concurrent restarts can also race each other and the invitation service.

Repair the notification/restart coordination in `/app/bin`:

- `/app/bin/omarchy-notification-send`
- `/app/bin/omarchy-restart-shell`
- `/app/bin/omarchy-system-sleep-lock`

Required behavior:

- `omarchy-notification-send` recognizes transient notification-service-unavailable failures (`The name is not activatable`, `was not provided by any .service files`, `ServiceUnknown`) and retries within a bounded retry window of at most 4 seconds total (when no daemon appears, tests require failure in under 5 seconds with at least 2 attempts). The first attempt may fail transiently; if a shell restart is active on the advisory lock at `${XDG_RUNTIME_DIR:-/run/user/$UID}/omarchy-restart-shell.lock`, wait for that lock to clear before retrying rather than burning the retry budget.
- Transient retry must preserve every option, hint, summary/body, `--exec`, `--action`, `--with`, and `-p` output. A successful retry must not leak earlier transient errors to stderr; exhausted retries must print the last error to stderr and preserve the failing status.
- Non-transient errors (for example `Call failed: Access denied`, exit 7) must fail immediately without retrying, preserving their stderr and exit status. A missing notification daemon must terminate within the bounded window (<5 seconds), never hang.
- `OMARCHY_NOTIFICATION_RETRY=0` disables retry and lock-waiting entirely (single attempt, original status/stderr). `omarchy-system-sleep-lock` must use this mode for its unsecured-session notification so security warnings fail promptly; preserve its `report_unsecured()` function name and existing shape.
- `omarchy-restart-shell` must hold an exclusive advisory `flock` on `${XDG_RUNTIME_DIR:-/run/user/$UID}/omarchy-restart-shell.lock` across the shell stop/launch/readiness window, including before lock-state checks so a queued restart re-checks the session after the previous one finishes. Release the lock before restarting invitation units and on exit (including failure paths). Preserve cover reveal, lock/relock handling, duplicate-shell cleanup, notification readiness wait, and readiness checks.
