When a laptop's keyboard backlight dims to `0` from a hardware idle timeout
before the screen locks, `omarchy-brightness-keyboard off` snapshots `0` via
`brightnessctl -sd`, so `omarchy-brightness-keyboard restore` on unlock leaves
the keyboard dark instead of restoring the user's chosen brightness level.

Fix `/app/omarchy/bin/omarchy-brightness-keyboard`. Only that file is collected
for checking.

Environment notes:

- `/app/omarchy/bin/omarchy-brightness-keyboard` is the stock Omarchy script
  supporting `[--no-osd] <up|down|cycle|off|restore>`.
- Support `OMARCHY_LEDS_PATH` (default `/sys/class/leds`) when discovering
  `*kbd_backlight*` devices for offline testing.
- `brightnessctl` and `omarchy-osd` are offline stand-ins under
  `/usr/local/bin/` backed by `$BRIGHTNESS_FIXTURE` state files.
- Persist user state under `${XDG_STATE_HOME:-$HOME/.local/state}/omarchy`
  (falling back to `$XDG_RUNTIME_DIR` if persistent state is not writable),
  serialized with a lock.

What must change:

- Record every successful manual brightness adjustment (`up`, `down`, `cycle`),
  **including an intentional `0`** (via `down` or `cycle`), so manual off
  survives subsequent `off` and `restore` calls even after an earlier lit lock.
- On `off`:
  - Read current brightness via `brightnessctl -d "$device" get` (fail
    non-zero without blanking if reading fails).
  - If current brightness is `0`, do **not** overwrite the saved preference and
    do **not** send a redundant `brightnessctl ... set 0` (redundant zero
    writes disrupt hardware wake triggers).
  - If current brightness is `> 0`, save that level (including seeding initial
    state on a first lit lock before any manual adjustment) and then set `0`.
  - If saving fails and the existing saved value does not already match, fail
    non-zero and leave the light on rather than losing the level.
- On `restore`:
  - If a valid saved level exists, read current brightness and call
    `brightnessctl -d "$device" set "$saved"` **only** when `saved != current`
    (no redundant `set` calls when already at the target level).
  - If no saved level exists (e.g. initial unknown `0`), leave brightness
    unchanged and exit `0`.
- Propagate `brightnessctl` errors: a failed `set` during `up`/`down`/`cycle`
  must exit non-zero and must **not** overwrite the last successful saved
  level; a failed `set` during `restore` must exit non-zero and keep the saved
  level intact for a later retry.

What must keep working:

- `up`, `down`, and `cycle` step calculation (`max / 10`, minimum `1`) on both
  small-range (e.g. `max=2`) and wide-range (e.g. `max=512`) keyboards.
- Calling `omarchy-osd -i keyboard -p <percent>` on manual adjustments unless
  `--no-osd` is passed.
- Exiting non-zero when no `*kbd_backlight*` device is found.
