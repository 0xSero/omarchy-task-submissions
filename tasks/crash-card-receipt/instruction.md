I had 100 critical notifications open when my renderer crashed. I dismissed
one card. The renderer crashed again three seconds later. There was room
this time, but I never got a diagnosis button.

Repair `/app/watch.sh` and `/app/deck.py` in this offline Omarchy replay.
Run `python replay.py` from `/app`. Of PIDs 801, 802 and 803, only 802 should
add a card. Keep the journal, wire helpers and demo unchanged. No real
desktop services, timers or external packages are needed.

### At the shell

A successful notification call can return an id even when the deck is full.
Add a read-only `hasId` operation to `query(method, number, state)`. For a
positive integer id, return the string `yes` only if its current reserved
slot still has a sender attached. Otherwise return `no`. Preserve `count`
and the unknown-method response.

- `reserved` maps slot names to current notification ids. Held cards and
  rows waiting for the next frame already own slots.
- `attached` is the set of slot names with a live sender.
- `visible` maps slots to ids in the last frame. An old card may linger
  after withdrawal or replacement. No field may be changed by the query.

### At the watcher

`wire.sh` sources your Bash file once. For each eligible alert, call
`omarchy-notification-send -p "$kind" "$app" "$detail"` exactly once.
Only on success with a printed id, ask
`omarchy-shell notifications hasId "$id"` exactly once. An id is decimal
1 through 4294967295 with no leading zeros. Only a successful reply whose
entire text is `yes` starts a cooldown. A failure, missing id or malformed
response leaves later events eligible. Do not retry or print diagnostics
on the wire. Keep arguments separate, including names with spaces.

Keep both clocks in `observe now stamp kind app detail`. Times are whole
seconds. The input already excludes ignored events.

- A crash carries a PID. Cool down by app across PIDs for 60 seconds of
  processing time (`now`). An event exactly 60 seconds later is eligible.
- An OOM kill carries `closed` or `survived`. Use the same receipt rule
  with separate cooldowns per app and outcome, independent of crashes.
- Every OOM record, even a suppressed or rejected one, updates the last
  kill's journal time (`stamp`). Suppress secondary crashes of any app from
  one second before through 15 seconds after that stamp, inclusive.
- Suppressed events make no helper calls and never extend a cooldown.
