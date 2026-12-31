When I Tab through Sound output with strong focus on, I keep losing the
outline. It fades into the selected output. If I leave the pointer over a
different output and Tab onto it, I get the hover treatment. Reloading a
theme can undo a fix that worked on startup.

Repair the opt-in focus treatment of this small Omarchy-style Qt Quick
shelf. Edit only `/app/theme.py` and `/app/ActionTile.qml`. Keep the Python
entry point and the tile's public properties and signal. Run
`python3 /app/preview.py` to render four frames in /tmp, without a display.

* With `strongFocus` on, only the tile holding Qt keyboard focus gets the
  strong outline. Focus beats hover on that tile. Follow Tab, Shift+Tab,
  selection changes and live theme or mode changes without reopening the shelf.
* The outline sits inside the existing bounds. Its width is the configured
  `focus-border-width` with a minimum of two pixels. For strong focus, the
  defaults are **2 px, palette text ink, opaque**. Apply explicit
  `[controls]` keys `focus-border`, `focus-border-alpha` and
  `focus-border-width` independently. These defaults apply both before a
  theme is generated (`source=None`) and when a key is absent in the TOML.
* Render the requested ink over the current tile fill. If the result has
  contrast of at least 3:1 against **both** the panel and the fill, keep
  that appearance across the whole outline. Otherwise use a legible
  alternative. A single color or two adjoining bands are fine. The outside
  edge must reach 3:1 against the panel and the inside edge 3:1 against
  the fill, all the way around. No gaps. Use WCAG relative luminance of
  the rendered sRGB colors and compare before rounding the ratio.
* Palette and ink colors are opaque `#RRGGBB`. Alpha is in [0, 1] and widths
  are integers in [0, 5]. The plain and selected fills can be on opposite
  sides of the panel in brightness.
* Keep fills, labels, geometry, selection, pointer clicks and key handling
  intact. Leave unfocused tiles alone. With strong focus off preserve the
  existing theme defaults, overrides and hover precedence exactly.
