# Per-camera V4L2 profiles are lost on USB replug

On an Omarchy workstation, UVC webcams reset their V4L2 controls whenever udev
reprocesses the device at boot or after a USB replug. Firmware returns
`power_line_frequency` to 50 Hz, which causes rolling-shutter LED banding under
60 Hz lighting, and manual exposure and white-balance settings are lost. Two
identical-model cameras need different settings per serial, while cameras with
no profile must be left untouched.

Repair `/app/bin/omarchy-v4l2-apply` and
`/app/etc/udev/rules.d/90-omarchy-v4l2-profiles.rules`. Sample profiles are in
`/app/etc/omarchy/v4l2-profiles/`.

The helper at `/app/bin/omarchy-v4l2-apply` must be executable (POSIX `sh` or
`bash`) and must behave as follows:

- It is invoked with the camera device node (for example `/dev/video3`) as
  `$1`. The udev environment supplies `ID_VENDOR_ID`, `ID_MODEL_ID`, and an
  optional `ID_SERIAL_SHORT`.
- It reads its settings from `OMARCHY_V4L2_PROFILE_DIR` (default
  `/etc/omarchy/v4l2-profiles`), calls `OMARCHY_V4L2_CTL` (default
  `/usr/bin/v4l2-ctl`), and logs warnings through `OMARCHY_V4L2_LOGGER`
  (default `/usr/bin/logger`).
- Exit 0 without calling `v4l2-ctl` when the device argument or a vendor/model
  ID is missing, when the vendor or model ID is not exactly four hexadecimal
  digits, or when no matching profile exists.
- Use the serial only when it is non-empty, contains only ASCII letters,
  digits, `.`, `_`, and `-`, and contains no `..` or path separator. Unsafe
  serials must fall back to the model profile, never escape the profile
  directory.
- Look up `<vid>-<pid>-<serial>.conf` first when the serial is usable and that
  file exists; otherwise use `<vid>-<pid>.conf`. If the serial profile exists,
  ignore the model profile completely.
- In each profile, ignore blank lines, strip `#` comments, and trim whitespace
  and carriage returns. Each remaining line is `control=value` where the
  control name starts with a lowercase letter and uses lowercase letters,
  digits, or underscores. Warn about malformed lines and skip them.
- Apply auto/mode controls first, in file order: names containing `_automatic`,
  names starting with `auto_`, and names ending with `_auto`. Then apply all
  remaining controls, also in file order. This matters because UVC rejects
  manual controls such as `exposure_time_absolute`,
  `white_balance_temperature`, and `focus_absolute` until their auto/mode
  control is in manual mode.
- Apply each control with one `v4l2-ctl -d <device> -c <control>=<value>` call.
  If a control is rejected (non-zero exit), warn about the rejected line on
  stderr and through the logger, skip it, keep applying the remaining controls,
  and still exit 0. Never let one rejected or malformed line abort the rest of
  the profile.

The rule file `/app/etc/udev/rules.d/90-omarchy-v4l2-profiles.rules` must
dispatch every USB/V4L2 capture node generically:

- Match `ACTION=="add"` or `"change"`, `SUBSYSTEM=="video4linux"`, and
  `ATTR{index}=="0"`. Do not fire for `ACTION=="remove"`, other subsystems, or
  metadata nodes with `index=="1"`.
- Do not hardcode a vendor or product ID; any camera model must reach the
  helper, which leaves unknown cameras untouched.
- Run `/app/bin/omarchy-v4l2-apply` with the device node (`$devnode`).
