# The screenshot picker skips my scratchpad

I put my notes over a tiled editor on the left display. Print offers the
editor but misses the notes. On a second layout a narrow strip of the editor
can still be clicked, yet Tab never visits it. Sometimes Return takes the
wrong crop after I move the pointer. Fix the shared window picker for these
frozen, synthetic Omarchy sessions.

Run `python /app/replay.py` to see the failures. Edit **only**
`/app/scene.py` and `/app/picker.py`, keeping the three public functions.
Use the Python standard library. There is no live compositor. This model
covers the window targets only, before monitor or freeform fallback.

## Contract

- `scene.rectangles(monitors, clients)` returns a list of distinct window
  boxes in first matching client order. Each box is an integer tuple
  `(x, y, width, height)`. Use global logical coordinates as supplied,
  including negative origins. Ignore mirrored outputs. The visible set spans
  **all** other outputs, including their active workspaces and any special
  workspace currently shown. A missing or null special workspace, or its
  ID of zero, means closed. Workspace names and focus are incidental.
  Omit hidden or unmapped clients and nonpositive sizes. Missing flags mean
  visible and mapped. The fixture shows the input shapes.
- `picker.pick(boxes, point)` returns the box highlighted at the integer
  point `(x, y)`, or `None` on empty space. Left and top edges belong to
  the box. Right and bottom edges do not. Smallest area wins, with the
  earlier box winning a tie. This is also what Return captures.
- `picker.hop(boxes, point, step)` handles Tab (`1`) or Shift+Tab (`-1`).
  Cycle only boxes that can win `pick` at **some** integer point. Order by
  `(y, x, width, height)`, wrapping at both ends. Start from the box under
  the pointer. From empty space choose the first or last respectively.
  Return a point that actually highlights the destination. Prefer its
  center `(x + width // 2, y + height // 2)` when it wins there.
  Otherwise any winning integer point is fine. With a single reachable
  box select it again. With none return `None`.

Don't mutate inputs or carry selection state between calls. The picker
needs to work on large multi-display layouts as well as tiny test scenes.
Search the rectangles, not every pixel in the desktop.
