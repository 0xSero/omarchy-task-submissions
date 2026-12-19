With Hyprland's `input.accel_profile` set to `flat`, slow pointer sweeps across
the Omarchy shell's menu (`shell/plugins/menu/Menu.qml`) and clipboard picker
(`shell/plugins/clipboard/Clipboard.qml`) leave the highlighted row stuck
behind the cursor. The default `adaptive` profile emits larger per-event deltas,
which masks the failure in `shell/Ui/PointerMoveGate.qml`.

Users also hit two related hover glitches in the same components:

1. Moving the pointer cleanly across a contiguous row boundary can wait for an
   extra position event before updating the highlight.
2. Clicking into a subordinate menu drops pointer navigation intent and always
   leaves the first row highlighted, even when the cursor is already sitting
   over another row in the opened submenu.

Fix the pointer-gating and selection handoff logic across
`/app/pointer_move_gate.py`, `/app/clipboard_picker.py`, and `/app/menu.py`.
Leave `/app/ui_types.py` unchanged.

Requirements:

- Deliberate slow motion composed of sub-threshold steps must accumulate until
  displacement from the last accepted reference point strictly exceeds
  `threshold` along either axis. Sub-threshold jitter oscillating within
  `threshold` of the accepted position must stay filtered out.
- Coordinates must remain anchored to the stable card (`reference_item`) so
  scrolling, filtering, or delegate layout shifts under a stationary pointer
  never hijack selection.
- Entering a row must evaluate pointer selection without waiting for a follow-up
  motion event, while still respecting the pointer gate.
- Opening the clipboard picker or menu, navigating with the keyboard, filtering,
  going back, or opening a subordinate menu from the keyboard must keep row `0`
  (or the keyboard-selected row) active and ignore any stale cursor sitting
  over the surface until genuine pointer movement occurs.
- Clicking a subordinate menu or link row with the pointer must accept the
  initial hover sample in the opened submenu so the row under the cursor is
  highlighted immediately, then resume normal movement gating on the next
  event. A keyboard action before that hover arrives must cancel the one-shot
  exception.
- Keep existing keyboard navigation, filtering, action dispatch, null-input
  safety, and input-list immutability intact.
