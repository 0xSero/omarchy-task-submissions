# The desktop and its watchdog vanished together

After an out-of-memory event on Omarchy, the whole Paseo application scope
disappeared. The watchdog did too. Manual launches can also race the watchdog
and open two windows. Fix /app/recovery.timer, /app/recovery.service and
/app/recover.py. These are staged user units. Do not install anything.

The deployment tool enables recovery.timer for the graphical session only.
Both units must stop with graphical-session.target and survive loss of the
app scope. Use a 15s first check and a 15s delay after each completed check.
Use a oneshot service after and requiring an already active graphical session
(Requisite), running /usr/bin/python3 /app/recover.py. Stick to simple INI
entries, single values, seconds with s suffix and the matching unit names.

Run python recover.py with one JSON snapshot per stdin line. The simulator
consumes the first snapshot immediately. To wait, print "wait 5" or "wait 20"
and consume ONE new snapshot. Print "launch desktop" or "launch daemon"
to ask UWSM for a separate application scope. Output only these lines.

* Stop silently at EOF or whenever the latest snapshot lacks an active
  session or a nonempty DISPLAY or WAYLAND_DISPLAY (either is sufficient).
* A live desktop is a non-zombie process for the current uid with exe
  basename electron or electron followed by digits, exact argument
  /usr/lib/paseo/packages/desktop (optional trailing slash), and no
  --type= argument. A title, stale scope or renderer alone doesn't count.
* If missing, wait 5 seconds. Launch Desktop only if still missing.
* At this point, even if Desktop was just launched, check the latest daemon
  evidence. A positive health check, an active standalone service or a live
  same-user process named exactly "Paseo Supervisor" or "Paseo Daemon" is
  sufficient. Otherwise wait 20 seconds and launch the fallback daemon only
  if evidence is still absent. Never retry Desktop in this second phase.

See incident.jsonl for the snapshot fields. A process has uid, state (Z is
zombie), exe, args and name. The env map can be empty.
