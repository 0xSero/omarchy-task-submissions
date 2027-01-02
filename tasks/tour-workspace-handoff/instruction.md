I hid the Quake console and started the Omarchy voice tour from “notes” on
my projector. It crashed. On another run it praised a move I hadn't made.
Repair `/app/route.py` and `/app/coach.py` in this offline replay. Run
`python demo.py` in `/app` for the projector case. Keep inputs unchanged.

### Before the demonstration

`plan(active, workspaces, layout)` returns global workspace IDs for
`home` and `away` plus a **local** `focus` slot, or None if there is room
for fewer than two stops. Each display owns ten numbered workspaces.
Block 0 owns 1–10, block 1 owns 11–20, etc.

- A numbered active workspace fixes the block, even if the layout disagrees.
  Otherwise look up its `monitor` by exact connector. Each saved layout row has
  a zero-based block, connector and description separated by tabs. The
  layout can be empty or out of order. Default to block 0 if absent.
- All workspaces have unique `name` strings. Numbered ones also have a positive
  integer `id`. Only numbered workspaces with a positive `windows` count take slots.
  Keep the current number if free, otherwise use the lowest free number.
  Pick the next free number after home for away, wrapping within the block.
  Focus home's slot (1–10) only when switching, otherwise return None in
  that field.

### When Omi hands over

`Lesson(route, active, clients, history)` takes a non-None plan and starts
at `close`. Capture the addresses on the then-active workspace, even if
it's named. This can differ from the launch workspace.
Client addresses have a `0x` prefix. Names are exact, including punctuation.
Later desktop changes must not change the snapshot.

`poll(history)` returns the current prompt. The log is an append-only list
of lines without line endings, one per string. Only events added since
the prompt appeared count. The next prompt appears
after the poll, so an entire batch can advance at most one step.

1. `closewindow>>addr` for a captured address (without `0x`) advances to `move`.
2. `movewindowv2>>addr,number,name` for any window going to the away slot
   advances to `back`.
3. `workspacev2>>number,name` for the home slot finishes at `done`. Stay there.

The two shortcuts follow slots across displays. Only the number field
counts, using positive ASCII decimal digits. Ignore unrelated events,
incomplete records (including empty fields) and nonnumeric destinations.
Names may contain commas.

The demo should choose home 22, away 23, focus 2 and report
`close, move, move, back, done`.
