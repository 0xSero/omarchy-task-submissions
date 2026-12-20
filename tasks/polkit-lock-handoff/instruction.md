An approval dialog can disappear under the lock screen and return on unlock. Sometimes an earlier request even changes the next dialog. Repair `Desktop` in `/app/handoff.py`. This is an in-memory model of the desktop prompt only. Keep its public API synchronous and use only the Python standard library. All inputs are synthetic events; no system integration is needed.

### Lock handoff

- Start blocked. `bind(service)` replaces the lock observation, even when passed the same object. `bind(None)` removes it. Each change immediately blocks the desktop and cancels any open request. A missing service or one still awaiting its first report cannot show prompts.
- `service.watch(report)` returns a stop function. Stop each superseded watch exactly once, even if replaced before `watch` returns. Only the current watch's reports count. A watch may deliver reports immediately, during teardown or long after being stopped.
- `clear` means discovery found an open desktop. `unknown` suspends prompts until discovery resolves. `intent`, `locked` and `stranded` each require an explicit `unlocked` report from the current watch before prompts can resume. A `clear` discovery result cannot undo this requirement, even after service replacement. `unlocked` also resolves pending discovery. Repeated open reports must not disturb an open prompt.

### Prompt behavior

- `request(ticket)` receives a distinct object with a `title` (titles can repeat). While open for business, start a single request via `ticket.listen(result)`. While blocked, finish each arrival as `cancelled` without listening. If another request arrives while one is active, cancel both without listening to the newcomer. Never queue or restore requests; allow fresh retries.
- `dialog()` returns `(title, edited, retry)` or `(None, False, False)` when closed. A new dialog starts with both flags false. `edit()` marks it edited and clears the retry flag; it does nothing when closed. A `retry` result resets edited and sets retry without closing. `approved` and `declined` close with the corresponding outcome. `dismiss()` and every transition to blocked close with `cancelled`.
- Deliver each terminal outcome once via `ticket.finish(outcome)`. Clear the dialog and retire the request **before** calling out. Ignore all further results for that request, even during another attempt with the same title.
- Calls into tickets and services may synchronously deliver results, inspect the dialog, submit another request or replace the service. Nested arrivals must see the new state (including a lock intent immediately); a new dialog or binding created in a callback must survive the outer call returning. There are no threads or timers.
