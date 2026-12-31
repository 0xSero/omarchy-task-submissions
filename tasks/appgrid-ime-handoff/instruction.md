I open the Omarchy app grid, switch to Japanese, and type にほん. The
candidate doesn't appear. Sometimes the Enter meant to confirm it opens
Files. If I close and reopen the grid, an old search can even replace the
new results. Ordinary typing mostly works.

Repair `/app/AppGrid.qml` and `/app/SearchLine.qml` in this reduced Qt Quick
launcher. Run `/usr/bin/python3 /app/demo.py` for two short reproductions.
The desktop and the asynchronous app index are stand-ins. The view receives
real Qt key and input-method events. No external input engine is needed.

Keep the root object's interface. The shell drives it like this:

* `openGrid()` starts an empty, focused search and emits one
  `lookup(ticket, "")`. Reopening after `closeGrid()` starts over, including
  when the previous composition never finished. `shown` reports visibility.
* `preview` is what the user sees in the search line, including any
  in-progress composition. `query` is the committed text. Issue one lookup
  per change to the latter. An edit may commit several characters, replace
  earlier text or continue composing something new in the same event.
  A candidate update or cancellation alone must leave the search intact.
* During composition, Return, keypad Enter, Escape and Up/Down must never
  reach the launcher actions. The input method sends completion or
  cancellation separately. Outside composition, keep ordinary text editing,
  including Backspace and insertion at the cursor.
* `reply(ticket, ids)` supplies ordered app IDs. Only the first reply to the
  current request may populate the list, even if two searches have the
  same text or span different openings. Use distinct integer tickets for
  the lifetime of the view. Replies can be immediate.
* Clear matches on every new search and on close. Expose `matchCount`
  and `currentId` (empty string without a match). Select the first match.
  Up/Down wrap, Return or keypad Enter emits `launch(appId)` once and closes,
  and Escape dismisses. Without a match, activation does nothing.

Only the two QML files are carried into a fresh copy for verification.
The component must still run offline with the supplied Qt installation.
