# A line across the slide

An Omarchy presenter draws on a USB touch display. Rotate it with
`omarchy hyprland monitor rotate --monitor DP-2 90` while two fingers are down.
Ink jumps across the slide. Unplugging the video cable while leaving USB
connected can put ink on the laptop. After plugging it back, the first vertical
stroke sometimes disappears.

Repair the offline overlay in `/app/ink.py` and `/app/panel.py`. Run
`python replay.py` from `/app` for a small trace. The replay stands in for
Hyprland display notifications and Linux type B multitouch input. Both have
already been converted to the tuples below. Keep the public API and leave
the replay unchanged. You only need the Python standard library.

## Replay contract

Create one `Ink(connector, bounds)` per panel. Call `feed(event)` with one tuple
at a time. Return a list of tuples, including an empty list for silent events.
Use integers for slot numbers, tracking IDs and pixel coordinates.
Inputs are valid and belong to the caller. Different panels can be interleaved.

* `("layout", outputs)` gives the current list of active displays. Each dict
  has a unique `name`, logical `x, y, width, height`, and `transform`. Other
  fields such as `focused` are hints for other clients. Draw only on the
  bound connector. Initially there are no displays.
* `("slot", s)` selects a nonnegative slot, initially 0. Selection persists.
  `("id", n)` sets its tracking ID. A nonnegative ID starts a contact, -1
  lifts it. Changing directly to a different ID replaces the contact.
  Repeating the same ID leaves it alone. An explicit lift followed by the
  same number is a new contact, even within one frame.
* `("x", n)` and `("y", n)` set one raw axis in the selected slot. Axes
  start unknown. The device sends only changed values. A slot keeps its
  axis readings across lifts, ID changes and layout changes, even while
  drawing is suppressed.
* `("syn",)` closes an input frame. Publish only the final state of each
  slot. Visit slots in increasing order. For each slot, first emit
  `("up", s, old_id)` if a published contact ended. Emit
  `("down", s, id, X, Y)` on its first drawable sample with both axes known,
  or `("move", s, id, X, Y)` if the same stroke changed logical pixel.
  A contact that came and went between reports leaves no ink.
* A change to the bound rectangle or transform, including loss or return
  of that connector, takes effect **immediately**, even mid-frame. Emit
  `("cancel", s, id)` once per published stroke in slot order. A cancel
  replaces any pending up. Fingers already down must stay silent until
  replaced or lifted, even if only one axis was known. Fresh touches may
  still draw alongside held fingers. Reordering or refocusing displays
  alone must leave pending input intact.
* `("resync", selected, slots)` is the adapter's recovery after a dropped
  input frame. Immediately cancel published strokes as above. Replace the
  entire device state with the selected slot and this snapshot dict
  `{s: (id, raw_x, raw_y)}`. Missing slots are empty with unknown axes.
  IDs in the snapshot use -1 for empty, axes may be None. Suppress
  contacts already down in the snapshot. Keep the current display layout.

## Mapping a sample

All numeric inputs are integers. Transforms range from 0 to 7.
Normalize the raw axes using the inclusive
`bounds = (xmin, xmax, ymin, ymax)`, with strictly increasing ranges. Clamp
each fraction to [0, 1]. For transforms 4–7 first reflect horizontally
(`u = 1 - u`). Then apply `transform % 4` clockwise quarter turns to the
pair in screen coordinates. One turn maps `(u, v)` to `(1 - v, u)`.

The positive logical dimensions already include rotation and scale. For each
axis use `origin + min(size - 1, floor(fraction * size))` with exact pixel
boundaries. Origins may be negative. Thus a 100 × 50 canvas at (-100, 20)
maps the sensor's top left to (-100, 20) at transform 0 and (-1, 20) at 1.
