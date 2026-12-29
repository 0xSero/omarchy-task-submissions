# Files forgets the start of my selection

In Omarchy's Files grid (Ctrl+3), I drag a box around the photos I want to share. Once the window scrolls, the first few disappear from the selection. Holding Ctrl can make the same photo blink in and out even when the box hasn't moved. Escape sometimes leaves the wrong set ready to send.

Run `node /app/demo.mjs` to see the problem. Repair `/app/gesture.mjs` and `/app/geometry.mjs` in this offline JavaScript model. In the plain drag, Bay, Lake and Reef should all stay marked after the scroll. Escape should bring back Lake and Wave. Only the two repaired files carry over. Keep the synchronous public interface `new Drag().send(event, view)` exported by `gesture.mjs`. Use Node 22 built-ins only. Layout, scrolling, keyboard shortcuts and ordinary clicks are handled by the caller.

## Following a drag

Each pane has its own Drag. It starts idle. Return `null` for ignored events. Every handled event returns a fresh array of unique selected file IDs in any order. Never modify the inputs or earlier results.

* `down` carries a pointer ID (`pointer`), viewport coordinates (`x`, `y`), a boolean `ctrl` and the existing `selected` IDs. Capture these when idle. Pointer IDs are integers, including zero. Ignore another down until the gesture ends. Ignore everything except down when idle.
* `move` and `up` supply a pointer ID and viewport coordinates. Ignore other pointers. Start dragging as soon as the pointer is at least 5 pixels from the press in straight-line distance, using raw viewport positions. Stay in drag mode even if the pointer comes back. An up supplies a final position even with no prior move. Return the final selection and go idle.
* A `frame` during a gesture supplies no coordinates. The pane may have scrolled, resized or refreshed its directory. Recompute using the last pointer position even without motion. Scrolling alone cannot start a drag.
* Until dragging, return the press selection. During a drag, return just the files hit by the box. With Ctrl held at press, toggle those hits against the **press** selection each time. A `cancel` (Escape) restores the press selection and goes idle. Always omit IDs missing from the current model. Files can disappear and reappear during a gesture.

## The box

The press fixes one corner in content coordinates for the entire gesture. For each endpoint, clamp the viewport position to `[0, width]` and `[0, height]` in its own view, then add that view's `left` and `top` scroll offsets. The box can extend off screen in any direction.

In the current view the `count` cells start at content (0, 0) and run in rows of `cols` from left to right. A cell measures `cw` by `ch`. Only its tile, inset by `padX` on both sides and `padY` above and below, counts. The box and tile must overlap with positive area. All measurements are in logical pixels and may include quarter pixels. Tile and viewport sizes and the column count are positive. Padding and scroll offsets are nonnegative.

`view.idAt(i)` reads a zero-based cell and returns a unique nonempty string or `null` for a placeholder. `view.has(id)` checks membership at low cost. IDs are opaque. Use the current arrangement even if cells have been recycled, sorted or reflowed.

The grid loads files on demand. Never read outside the model. Per event, allow at most eight `idAt` calls plus one per cell the active box overlaps with positive area, counting the entire cell including padding. With no active box the allowance is eight. A thin strip in a large folder should be cheap.
