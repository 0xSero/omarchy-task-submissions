I switched themes while watching a video. The new Omarchy shell thought
nothing was playing and let the screen lock. Sometimes the opposite happens.
After I close the player, an old "Video Wake Lock" keeps the screen awake.

Reproduce it with `dbus-run-session -- python /app/demo.py`. A session
process owns `org.freedesktop.ScreenSaver`. Each shell has its own short-lived
pipe to `shell.py`. The two browser object paths, D-Bus plumbing and JSON
format are already in place. Fix only `/app/registry.py` and `/app/bridge.py`.
Keep their public interfaces. Only these files transfer to the verifier.

### Session

* Every `inhibit(sender, app, reason)` returns an independent, live, nonzero
  uint32 cookie, including identical calls. Start at `first` and count up,
  wrapping to 1, skipping zero and occupied cookies. At `limit` live cookies
  raise `OverflowError` without changing anything.
* Only the same unique D-Bus sender can release its cookie. Ignore unknown
  cookies. One client's disconnect removes all its own entries together.
  Releasing a well-known name such as an MPRIS alias is not a disconnect.
  A shell restart must leave the player's cookies usable.
* `rows()` returns the outstanding app/reason pairs in acquisition order,
  preserving duplicates and text. The bus sends `NameOwnerChanged(name, old,
  new)` for unique names like `:1.7` as well as aliases.

### Shell

* `owner_changed(owner)` supplies the current unique service name, or `None`
  when unavailable. On first observation publish the actual state, including
  an empty list if absent. On loss clear the view. On replacement follow the
  new owner. Repeated reports of the same owner are harmless.
* Use `bus.listen(owner, callback)` for full replacement lists. It returns
  a cancellation function. Keep only one current subscription, none when
  absent. Use one asynchronous `bus.snapshot(owner, callback)` per attachment.
  Both deliver lists in the format of `rows()`.
* Changes can arrive while the initial snapshot is in flight. Show them
  immediately. That snapshot can be stale, even when the change repeated
  the last visible list. Old callbacks can also run after cancellation or
  after the **same** unique owner reacquires the name. Never publish lost
  state or let a late callback roll back a newer view.
* Call `publish(rows)` once for each distinct consecutive view. Avoid
  speculative empty frames, polling, extra reads and blocking the event loop.
