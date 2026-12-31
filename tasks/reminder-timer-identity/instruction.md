I set two five-minute reminders from shortcuts in the same second. The second
command failed, Upcoming showed its text anyway, then the first message rang.
Later I tried clearing reminders while the user manager was busy. I got an
all-clear even though one was still running and had lost its label.

Repair only `/app/bin/omarchy-reminder`. Keep the existing CLI and notification
format. The verifier provides these commands on PATH, with the same interfaces
used by the script. No desktop or live user bus is available.

* Each positive decimal minute request (including 08) needs its own user timer
  and service, even for concurrent requests with identical text. Normalize
  minutes to decimal. Use the existing systemd-run options and append a unique
  nonempty alphanumeric token after a dash to
  `omarchy-reminder-<minutes>m-<epochSeconds>`. Keep reading legacy names
  with no token. Don't wait for the clock to tick.
* Keep custom text literally in the existing per-unit .message file under
  `$XDG_RUNTIME_DIR/omarchy-reminders` (fallback /tmp as before). Default
  reminders need no file. A rejected registration must fail without confirmation,
  residue or changes to other messages. Confirm successful sets as before.
  The manager later executes the supplied command argv in a fresh process.
  Deliver the original text or default at critical urgency and remove only
  that reminder's message. Text can include quotes, newlines and shell syntax.
* show and list display pending reminders in manager order. Use the existing
  list-timers text interface and NextElapseUSecMonotonic query. Remaining time
  comes from that deadline in whole seconds minus SECONDS_SINCE_BOOT (or uptime).
  Skip unavailable or elapsed deadlines. The parenthesized local clock time
  comes from the embedded creation epoch plus duration, even across midnight.
  Keep the existing empty state. Listing is read-only.
* clear takes one list-timers --all snapshot. Manage only well-formed names
  paired with their matching .service. Ignore other rows on display too.
  Attempt both units of every owned pair, continuing past errors. The manager
  accepts one or more explicit units per stop. A batch can partially succeed
  with a nonzero exit, and stopping an already stopped member is safe.
  Delete a message only after both stops are confirmed. Leave unrelated files,
  orphans and later arrivals alone. On enumeration or stop failure return
  nonzero without claiming all clear. A retry must work. Empty clear succeeds.

Use the supplied command shapes, including --user. The manager lists both
members until both have stopped. Deadlines use the script's existing timespan
units. Input minutes are small, messages have no trailing newline, and the
runtime directory is private and writable. Bash and Python 3 are available.
