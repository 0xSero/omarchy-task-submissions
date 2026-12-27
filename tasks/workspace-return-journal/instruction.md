# My editor came back on 15

My editor and chat used to return to 11 and 12 after redocking. They now
land on 15 and 16 with 11–14 sitting empty. A workaround moved the editor
back but folded my standalone terminal into its tab group. When a move
gets refused, another reconnect can leave half my windows behind.

Fix `restore(desk, journal)` in **/app/restore.py**. Run
`python compositor.py` in /app for the offline reproduction. Use the
Python standard library and the public methods of the supplied simulator.
It models one returning output, with no real display or system changes.

## Placement

* The laptop loaned some of slots 1–10 to the unplugged output. The
  UTF-8 JSON file at Path `journal` maps each borrowed slot (a decimal
  string) to `[original, destination]` in the returning ten-slot block
  `desk.first` through `desk.first + 9`. Originals are distinct. A null
  destination means unassigned. Listed sources are temporary and still
  hold windows. Reservations are distinct. A reserved slot is either free of windows
  or persistent with groups from that source alone. Only persistent slots
  can hold part of a returning workspace.
* Honor existing reservations first, including any groups already moved
  there. Then give **all** unassigned sources their exact original slot
  where available. For the rest, in ascending numeric source order, try
  the same position as the borrowed slot (e.g. 3 prefers 13), then the
  lowest available ID. Leave any overflow parked with its record intact.
* A slot is free if unreserved and either absent or empty. User slots with
  windows and unlisted laptop workspaces are off limits. Keep every persistent slot,
  even if empty. Leave unused temporary slots alone.

## Moving and retrying

Read `compositor.py` for the API. Each tuple of addresses is one group,
including a standalone window as a singleton. Preserve group boundaries
and the order of tabs inside each group. The order *between* groups is
immaterial. Use whole-workspace renumbering for an absent destination
or an empty temporary placeholder (vacate it first). Only persistent
destinations require individual group transfers. Preserve the original
grouping preference and focus on every return.

Only rename and send can raise `compositor.Busy`, before changing the
desktop. Stop at the first refusal and return False. Keep successful
moves. Record each partially moved source's destination in the journal
so a fresh invocation can finish it without splitting workspaces. You may
also save the other planned reservations before dispatching them.
No need to recreate a vacated placeholder on refusal. Completed sources
must be absent from the journal, which must remain a JSON object even
when empty. Keep unfinished origins unchanged. Do not write elsewhere.

Return True on a normal pass, including a full output. Replaying a settled
state must not move anything. A retry sees the desktop and the journal as
you left them. No other state survives between invocations. There are no
concurrent edits, filesystem failures or process kills in this exercise.
