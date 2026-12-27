# Removing English brings it right back

In Omarchy’s keyboard picker I unchecked English (US), leaving Russian
followed by Portuguese. The picker put English back. Then a workaround
made me start every session in Portuguese. After switching by hand, I
also need my choice to survive a config reload.

Run `python seat.py` in `/app` for a reproduction. Repair **only**
`/app/bridge.py`. Its three callbacks must work across independent
invocations. The supplied `seat.py` models Hyprland and the keyboard
group in Fcitx5. Use the public methods below. No actual display, home
directory, network or packages are needed.

## Saving from the picker

`save(seat, selected)` receives a list of one to three distinct, valid
XKB tokens. A token is a layout, optionally followed by a colon and a
variant. Keep the caller's list intact. Its first item is the typing
default. The cycle wraps, so the successor of every item matters.

- Physical slot zero, also the Fcitx group, must be the **first**
  shortcut-capable selection. Import `shortcut_capable` from `seat`.
  Rotate the entire cycle so this item comes first. If none
  qualifies, prepend plain `us` to the physical cycle. This fallback
  participates in cycling and appears last in the reopened picker.
- Persist the physical map with `seat.write(text)`. Write one
  newline-terminated `XKBLAYOUT=` line of comma-separated base names,
  then `XKBVARIANT=` with a comma-separated slot per name, including
  empty slots. Only when the typing default is outside slot zero,
  append `XKBDEFAULT=` with the complete typing token and a newline.
  Saving replaces the file. For example, selecting `ru,pt,us:dvorak`
  should write the following file.

  ```text
  XKBLAYOUT=pt,us,ru
  XKBVARIANT=,dvorak,
  XKBDEFAULT=ru
  ```

- Reload the map with `seat.reload()`, verify it via `seat.live()`,
  then set and verify the full shortcut token with `seat.set_group(token)`
  and `seat.group()`. Either service can silently refuse an update once.
  On mismatch, raise `RuntimeError` after restoring the previous file
  exactly (including comments or absence), live map, group and per-device
  indices. `seat.read()` returns text or `None`. Writing `None` removes
  the file. Saves begin with the previous map loaded. A missing file
  loads plain US.
- On success, select the typing default on eligible keyboards, even
  if it is now slot zero. Reload can retain an old numeric index or
  reset it to zero if the map shrank.

## Reopening and session events

`seat.live()` returns two CSV strings, layouts and variants. Omitted
trailing empty variant slots mean the same as explicit empty slots.
Use complete tokens throughout. `fields(text)` in the seat module
parses the saved assignments.

`picker(seat)` returns the live list rotated to the saved typing default
without changing anything. Trust that default **only** when it is a
member of the full saved map and that map matches the live map in order,
including variants. Otherwise return the live list unchanged.

`on_session(seat, "login")` restores a trustworthy explicit default.
Without one it does nothing. `on_session(seat, "reload")` always leaves
the session alone. Neither hook may rewrite settings or change Fcitx.

`seat.devices()` returns dictionaries with `name`, `layout`, `variant`
and `active_layout_index`. Use `seat.switch(name, index)` only for a
device whose own full map matches the current live map and whose index
is neither `None` nor already at the target. This includes restoration
after a failed save. Decide by map and index, never by device name.
Use only these APIs and the standard library. Keep no other state.
