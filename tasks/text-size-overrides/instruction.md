# Changing text size breaks my dotfiles

My shell uses 14 px, but `omarchy display text size` reports 12. After I
choose 16, my file has two font tables. Reset leaves the 14 in place.
Alacritty is linked to my dotfiles and I want to keep my comments.

Run `cd /app && python demo.py`. Fix only `/app/overrides.py`, the file
adapter in this offline reproduction. Use the supplied home directory
(a pathlib Path) and the notification callback. No real desktop is needed.

- `current(home)` returns (shell pixels, terminal points) without writing.
  Read `base-size` in the top-level `[font]` table of
  `~/.config/omarchy/shell.toml` (default 12). Read `size` in the top-level
  `[font]` of `~/.config/alacritty/alacritty.toml` (default 9). Return
  None for terminal points if that file is absent.
- `apply(home, px, gtk_points, notify)` takes integer pixels from 9 to 20
  or None for reset. Set shell pixels and, only for an installed Alacritty
  config, set points to 9 × px / 12 rounded to the nearest integer, halves
  up. Reset removes the shell override line and sets Alacritty to 9 points.
  Create a missing table or key when setting a value. Never create a shell
  file or table just to reset it.
- After both files are ready, call `notify` once. Pass None on reset.
  Otherwise scale the GTK interface font (`gtk_points`, a positive integer)
  by px / 12, round to whole points with halves up, divide by gtk_points
  and pass the result as a string with four decimal places.
- Reject out-of-range pixels and invalid TOML, including duplicate tables,
  with ValueError. Check both documents before writing anything or calling
  the notifier. Reading broken TOML must also raise ValueError.

Use Python 3.12 TOML syntax. Input is UTF-8, with either LF or CRLF per
file. Tables have bare names (possibly dotted). The settings use bare
keys on their own lines and ordinary positive decimal numbers, possibly
fractional for Alacritty. No dotted keys or inline tables define the
settings. Headers can have padding and adjacent comments, e.g.
`[ font ]# desk`. Other tables, comments and multiline strings can
contain lookalikes. Treat them as user data.

Replace only the number of an existing setting. Removing a setting drops
its whole line including any attached comment. Leave every other line in
place, including an emptied header. When inserting, keep the file's line
ending style and add only the necessary lines and separators. Keep file
permissions and follow existing symlinks without replacing them. Files
are writable, links resolve, and there are no concurrent writers.
