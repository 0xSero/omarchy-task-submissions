On a notched MacBook the Omarchy bar bunches the middle widgets up against the tray. Changing the notch setting also moves the clock on an external monitor. With long labels the widgets can overlap the outer sections.

Repair `/app/cutouts.py` and `/app/bar.py` in this synthetic, offline layout engine. Keep these two APIs. Recompute from each call's inputs without modifying them; screens share settings and widget sizes can change in place. All horizontal intervals are half-open, in integer logical pixels.

### `cutouts.notch(screen, panels, override)`

`screen` has physical integer `width` and `height`, positive `scale` (possibly fractional), boolean `internal` and `edge` (`top` or `bottom`). The logical bar width W is floor(width / scale). `panels` lists records with distinct physical dimension pairs (`width`, `height`), nonnegative integer `top` and optional `cutoutWidth`.

- Return `None` (flat) unless this is an internal top bar with a matching panel of positive `top`.
- Use the logical `override` if usable, otherwise the panel's physical `cutoutWidth` divided by scale. In either case the supplied value must be a positive integer (not a boolean) and the resulting logical span D must be strictly less than W. If neither works return `()` (unknown span).
- For a known span return the centered interval `(floor((W-D)/2), ceil((W+D)/2))` covering the entire cutout.

### `bar.layout(screen, panels, override, groups, margins, spacing)`

`groups` maps any subset of `centerBegin`, `center`, `centerEnd` to ordered lists of `(unique_name, width)`. Pack in that section order, skipping zero-width widgets and empty sections. `spacing` gives `(gap_between_widgets_in_one_section, gap_between_nonempty_sections)`; never add both at a boundary. `margins` gives `(left, right)` already reserved by outer widgets, including clearance. All these measurements are nonnegative logical integers, with left + right ≤ W.

- **Flat:** Center the `center` section on the screen, or the whole strip if that section is empty. Round the preferred origin down. Maximize the length of strip visible between the margins (including gaps), choosing the position closest to that preferred origin.
- **Known:** End `centerBegin` one section gap before the cutout. Start `center` and `centerEnd` as one strip one section gap after it. Keep these anchors even on overflow; never move widgets across the cutout.
- **Unknown:** End the whole strip at W − right. Show only the right half, starting at ceil(W/2).

In all modes clip to `[left, W − right)`. Return a dictionary from widget name to its visible `(start, end)`, including partial widgets but omitting fully hidden ones. Clipping must not move other widgets.
