# Running, but missing from the Omarchy tray

My tray-only applications sometimes disappear after login. Launching
again can leave two copies. Restarting the bar can hide a running app.

Repair /app/tray.py. This offline adapter replays events from login,
the process supervisor and the StatusNotifierWatcher on the session bus.
Keep replay(events) returning a chronological list of action tuples.
Use only the supplied events. No sleeping, processes or bus access.

* ("login", app) requests autostart. Two launchers can request the same
  app. Emit ("start", app) once when a watcher is present and there
  is neither a pending start nor a live instance. Queue earlier requests
  in first-request order. A start stays pending across bar restarts.
* ("live", app, instance) announces a running instance, including one
  started manually. It supersedes any previous instance and satisfies a
  pending start. Register it even without a login request.
* ("exit", app, instance) clears only that current instance. Do not
  relaunch on exit or on a later bar restart without a fresh request.
* ("owner", unique_name) announces the current watcher. A replacement
  can arrive without an intervening loss. ("lost", unique_name) clears
  only the matching current owner. Owner and instance IDs are unique
  across lifetimes. Notifications may repeat.
* Whenever both endpoints become available, emit
  ("register", app, instance, unique_name) once per live pair.
  On owner change, re-register survivors in app-name order before
  flushing queued starts. Starting and registering are distinct actions.

Do not mutate the input or carry state across replays. Events are
well-formed. Stale losses and exits can arrive late. For example,
login twice, owner, live should yield one start then one registration.
