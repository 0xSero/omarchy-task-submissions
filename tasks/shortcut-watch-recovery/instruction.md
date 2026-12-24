After I switched Omarchy channels, Super+Space and my volume keys died.
Installing the replacement package didn't bring them back. Sometimes a
shortcut edit also blanks the menu until the editor finishes saving.

Fix `ShortcutList` in `/app/shortcuts.py`. This is a headless Python
reproduction of the shell. Run `python /app/demo.py` to see one swap.
The package owns both `default/omarchy/shortcuts` and its directory. Either
can disappear or be replaced. The shell must keep running.

* Load on startup. Follow subsequent edits, including atomic saves and edits
  after the entire directory comes back. A writer may finish at any point
  during recovery. Keep the existing parser and publish each changed set
  once. Publishing an unchanged set also tears down live key bindings.
* When the source can't be watched, read or decoded, keep the last published
  set. Recover even at cold start or if no more events arrive. Use the
  desktop's first `fast_count` retry delays of `fast_ms`, then `slow_ms`
  indefinitely. Repeated failures from change notifications must neither
  postpone the next retry nor consume retry slots. Reset after success.
* Additions alone take effect immediately. If any active name would disappear,
  hold the **whole** change until a fresh read after `settle_ms` confirms
  exactly the same file contents. This includes same-size replacements and
  intentional empty files. Different text starts a new wait if still needed.
  Repeated events for identical text must neither approve it early nor delay
  it. A failed read or a return to the active set breaks confirmation.
* Stay event driven while healthy. Leave no timer after recovery or
  confirmation unless a new wait is required. Never sleep or modify the files.

Use the interface in `desktop.py`. The shell calls `update(event)` with
`start`, `change` or `timer`. Use `watch()` for notifications, `read()`
for the current UTF-8 text, `active` and `publish(names)` for registrations,
and `later(ms)` for the single replaceable timer (`None` cancels). Timing
settings and `now` are in milliseconds. Only `/app/shortcuts.py` is carried
to the verifier. Use the Python standard library.
