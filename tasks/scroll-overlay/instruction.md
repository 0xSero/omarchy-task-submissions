On Omarchy I drag the scroll screenshot region down to the bottom of the
monitor. My long screenshot has a progress counter printed over the article
once per frame. Moving the selection up can put the hint over Auto instead.
When auto-scroll stalls, I sometimes click Continue and get Back.

Repair the small offline reproduction in `/app/layout.py` and `/app/panel.py`.
Run `python demo.py` to replay one session. `desktop.py` models the toolkit.
Keep its API and the three public Panel methods. Only the two repaired files
are carried to the verifier. Use the Python standard library.

* `show(view)` must leave the live layer on screen. Use one of the toolkit's
  bar docks, keeping it clear of the selection whenever possible. Subject to
  that priority, show the measured status at a badge dock whenever **any**
  eligible pair keeps the badge clear of both the region and the bar.
  Otherwise omit the badge. Ties are fine. The whole strip has a background.
* Boxes are half-open. At the output scale, round the left and top down and
  the right and bottom up. The bar and badge each paint one extra device
  pixel on all four sides. The capture has no such border. Touching edges
  with no shared pixels are safe. Views are at least 640 by 160 logical units
  with a positive scale and a nonempty selection inside the output.
* `hit(x, y)` returns the action under the logical pointer or `None`.
  Only the actual button interiors take clicks. The gutters, status and
  outlines must let the page receive input. Any view field can change
  between calls to `show`, even with an unchanged selection.
* `grab()` must read exactly one clean frame of the original region and
  return that exact object. Keep an already clear layer on screen without
  blinking. Even when the region fills the output, the controls must be
  available between frames. If readback fails, propagate the same error.
  In either case leave the same live layer displayed with nothing different
  pending. Use only the three surface methods documented in `desktop.py`.
  The user can retry immediately. Do not crop, cover or edit the frame.

The phase is `select`, `running` or `stalled`. Readback happens in the last
two. A surface accepts its first view before any clicks or grabs.
